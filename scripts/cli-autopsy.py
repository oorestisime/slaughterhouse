#!/usr/bin/env python3
"""Runs queries that are slow, fail, are stopped or run out of memory, and checks what `slaughter autopsy` says about
each: the facts, no value that it should hide, and what it could not see. Usage: cli-autopsy.py [PORT]
It makes older tables of the query log in the database `system`, so only for a test server."""
import atexit, os, re, socket, subprocess, sys, threading, time

PORT = sys.argv[1] if len(sys.argv) > 1 else "9000"
OURS = [os.path.dirname(os.path.dirname(os.path.abspath(__file__))) + "/bin/slaughter", "--port", PORT]
# Letters only, as ClickHouse takes long names with digits for values.
D = "autopsy_py_" + "".join(chr(97 + b % 26) for b in os.urandom(8))
OLD = f"query_log_{os.getpid()}"
STEPS = f"processors_profile_log_{os.getpid()}"
SECRET = "swordfish"
os.environ.pop("SLAUGHTER_AGENT", None)

failed = 0
def check(name, ok, why=""):
    global failed
    if not ok:
        failed += 1
        print("FAILED", name, why)

def theirs(sql, *args, ok=True):
    r = subprocess.run(["clickhouse", "client", "--port", PORT, "-n", *args], input=sql, capture_output=True, text=True)
    if ok and r.returncode:
        sys.exit(f"{sql[:300]}\n{r.stderr[:600]}")
    return r.stdout

def run(name, sql, *args, ok=True): return theirs(sql, "--query_id", f"{D}-{name}", *args, ok=ok)

BEGAN = theirs("SELECT now()").strip()
shown = []
def autopsy(name, *args, code=0, whole=False):
    r = subprocess.run(OURS + ["autopsy", name if whole else f"{D}-{name}", *args], capture_output=True, text=True, timeout=120)
    out = r.stdout + r.stderr
    check(f"exit code for {name} {args}", r.returncode == code, out[-600:])
    if "--values" not in args:
        shown.append((name, out))
    return out

def has(what, out, *words):
    for w in words:
        check(f"{what}: {w}", re.search(w, out), out)

def cleanup(): theirs(f"DROP DATABASE IF EXISTS {D} SYNC; DROP TABLE IF EXISTS system.{OLD} SYNC; DROP TABLE IF EXISTS system.{OLD}1 SYNC; DROP TABLE IF EXISTS system.{OLD}2 SYNC; DROP TABLE IF EXISTS system.{STEPS} SYNC; DROP TABLE IF EXISTS system.{STEPS}1 SYNC; DROP USER IF EXISTS {D}_log, {D}_none, {D}_all, {D}_few, {D}_break, {D}_fixed, {D}_cut, {D}_two, {D}_mute, {D}_some", ok=False)
atexit.register(cleanup)
theirs(f"""CREATE DATABASE {D};
CREATE TABLE {D}.visits (user_id UInt64, day Date, city String, email String, INDEX by_email email TYPE bloom_filter GRANULARITY 1) ENGINE = MergeTree PARTITION BY toYYYYMM(day) ORDER BY (user_id, day);
INSERT INTO {D}.visits SELECT number % 50000, toDate('2026-01-01') + number % 90, ['Athens', 'Berlin'][number % 2 + 1], concat('{SECRET}', toString(number)) FROM numbers(1000000);
CREATE TABLE {D}.`od.d na'me` (`a b` UInt64) ENGINE = MergeTree ORDER BY `a b`;
INSERT INTO {D}.`od.d na'me` VALUES (1);
CREATE VIEW {D}.careful AS SELECT * FROM {D}.visits WHERE user_id = (SELECT max(user_id) FROM {D}.visits);
CREATE TABLE {D}.users (id UInt64, name String) ENGINE = MergeTree ORDER BY id;
INSERT INTO {D}.users SELECT number, toString(number) FROM numbers(1000);
CREATE VIEW {D}.known AS SELECT id FROM {D}.users WHERE name != '{SECRET}';
CREATE USER {D}_log SETTINGS readonly = 1; GRANT SELECT ON system.query_log TO {D}_log;
CREATE USER {D}_none SETTINGS readonly = 1;
CREATE USER {D}_all SETTINGS readonly = 1; GRANT SELECT ON *.* TO {D}_all; GRANT READ ON REMOTE TO {D}_all;
CREATE USER {D}_few; GRANT SELECT ON *.* TO {D}_few; REVOKE SELECT ON system.processors_profile_log FROM {D}_few; REVOKE SELECT ON system.metric_log FROM {D}_few; REVOKE SELECT ON system.asynchronous_metric_log FROM {D}_few;
CREATE USER {D}_break SETTINGS max_rows_to_read = 1, read_overflow_mode = 'break'; GRANT SELECT ON *.* TO {D}_break;
CREATE USER {D}_fixed SETTINGS max_memory_usage = 3000000000 CONST; GRANT SELECT ON *.* TO {D}_fixed;
CREATE USER {D}_cut SETTINGS timeout_overflow_mode = 'break' CONST; GRANT SELECT ON *.* TO {D}_cut;
CREATE USER {D}_two SETTINGS readonly = 2; GRANT SELECT ON *.* TO {D}_two;
CREATE TABLE {D}.skips (k String, n UInt64, INDEX odd length(repeat(k, 2)) TYPE minmax GRANULARITY 1) ENGINE = MergeTree ORDER BY n; INSERT INTO {D}.skips SELECT toString(number), number FROM numbers(100);
CREATE TABLE {D}.shown (k String, n UInt64, PROJECTION p (SELECT repeat(k, 2), count() GROUP BY repeat(k, 2))) ENGINE = MergeTree ORDER BY n; INSERT INTO {D}.shown SELECT toString(number), number FROM numbers(100);
CREATE USER {D}_mute SETTINGS log_query_settings = 0; GRANT SELECT ON *.* TO {D}_mute;
CREATE USER {D}_some SETTINGS readonly = 1; GRANT SELECT ON *.* TO {D}_some;
CREATE TABLE {D}.keys (k String, day Date, n UInt64, x String ALIAS concat(k, '{SECRET}'), INDEX i concat(k, '{SECRET}') TYPE bloom_filter GRANULARITY 1, INDEX t concat(k, '{SECRET}') TYPE set(100) GRANULARITY 1, PROJECTION p (SELECT concat(k, '{SECRET}'), count() GROUP BY concat(k, '{SECRET}')))
ENGINE = MergeTree PARTITION BY substring(concat('{SECRET}', k), 1, 1) ORDER BY (concat(k, '{SECRET}'), n) TTL day + if(k = '{SECRET}', 10000, 20000);
INSERT INTO {D}.keys SELECT toString(number), '2026-01-01', number FROM numbers(20000);
CREATE TABLE {D}.guarded AS {D}.users; INSERT INTO {D}.guarded SELECT * FROM {D}.users;
CREATE ROW POLICY guard ON {D}.guarded USING id IN (SELECT user_id FROM {D}.visits WHERE NOT ignore(email)) TO ALL""")

SCAN = f"SELECT count() FROM {D}.visits WHERE city != '{SECRET}' AND NOT ignore(email)"
for _ in range(4): theirs(SCAN)
# Not 3: that is what a Mac with 3 cores has by itself, and then nothing was changed.
run("scan", SCAN, "--max_threads", "2", "--log_comment", SECRET)
run("key", f"SELECT count() FROM {D}.visits WHERE user_id = 7 AND day > '2026-02-01' AND email IN ('{SECRET}7', '{SECRET}8')")
BIG = ["--max_memory_usage", "40000000", "--max_bytes_before_external_group_by", "0", "--max_bytes_ratio_before_external_group_by", "0", "--max_threads", "4"]
run("group", f"SELECT email, count(), groupArray(city) FROM {D}.visits WHERE email != '{SECRET}' GROUP BY email FORMAT Null", *BIG, ok=False)
run("join", f"SELECT count() FROM {D}.visits AS a JOIN {D}.visits AS b ON a.email = b.email WHERE a.city != '{SECRET}'", *BIG, "--join_algorithm", "hash", ok=False)
run("spill", f"SELECT email, count() FROM {D}.visits GROUP BY email FORMAT Null", "--max_bytes_before_external_group_by", "5000000", "--max_threads", "2")
run("user", f"SELECT email, count(), groupArray(city) FROM {D}.visits GROUP BY email FORMAT Null", "--max_memory_usage_for_user", "40000000", *BIG[2:], ok=False)
run("late", f"SELECT sleepEachRow(0.2), '{SECRET}' FROM numbers(50) SETTINGS max_block_size = 1, max_execution_time = 1", ok=False)
run("throw", f"SELECT throwIf(email = '{SECRET}1', '{SECRET} in an error') FROM {D}.visits FORMAT Null", ok=False)
run("insert", f"INSERT INTO {D}.visits SELECT number, '2026-01-01', '{SECRET}', '' FROM numbers(1000)")
# clickhouse client does not send what does not parse.
subprocess.run(OURS + [f"SELEC '{SECRET}' FROM {D}"], capture_output=True)
run("scalar", f"SELECT count() FROM {D}.visits WHERE user_id = (SELECT max(user_id) FROM {D}.visits WHERE city = '{SECRET}')")
run("view", f"SELECT count() FROM {D}.careful")
run("again", f"WITH u AS (SELECT id FROM {D}.known) SELECT count() FROM {D}.visits AS v JOIN u AS a ON v.user_id = a.id JOIN u AS b ON v.user_id = b.id JOIN u AS c ON v.user_id = c.id")
run("from", f"SELECT count() FROM (SELECT * FROM {D}.visits WHERE user_id = 5) SETTINGS max_threads = 2")
run("odd", f"SELECT `a b` FROM `od.d na'me` WHERE `a b` = 1", "--database", D)
run("keys", f"SELECT count() FROM {D}.keys WHERE concat(k, '{SECRET}') = '7{SECRET}' AND n > 3")
run("mute", f"SELECT count() FROM {D}.visits WHERE user_id = 8", "--user", f"{D}_mute")
# EXPLAIN would do work for these, or nobody knows. Some leave a trace.
TRACE = f"{D}-trace"
RISKY = [f"SELECT extract(DAY FROM (SELECT max(day) FROM {D}.visits WHERE NOT ignore(email)))", f"SELECT 1 IS DISTINCT FROM (SELECT max(user_id) FROM {D}.visits)", "SELECT sleep(0.1)", "SELECT repeat('x', 1000)",
    f"SELECT * FROM remote('127.0.0.1:{PORT}', {D}.users) LIMIT 1", "SELECT * FROM numbers(3)", f"SELECT count(name) FROM {D}.guarded", f"SELECT count(name) FROM (SELECT * FROM {D}.users SETTINGS max_threads = 1)", "SELECT length(range(1000))",
    f"SELECT count() FROM (SELECT * FROM {D}.users) WHERE hostName() != '' AND name IN (SELECT toString(user_id) FROM {D}.visits)", f"SELECT count() FROM system.tables WHERE database = '{D}'",
    f"SELECT count() FROM {D}.skips WHERE n = 5", f"SELECT count() FROM {D}.shown WHERE n = 5"]
for i, sql in enumerate(RISKY): run(f"risky-{chr(97 + i)}", sql)
run("nothing-read", "SELECT 1")
run("comment", f"/* {SECRET} */ SELECT 1 -- {SECRET}\n, '{SECRET}' AS x")
run("param", f"SELECT count() FROM {D}.visits WHERE city = {{c:String}}", "--param_c", SECRET)
evil = f"{D}' OR 1=1 --`\"\\ \x1b[31m"
theirs(f"SELECT '{SECRET}'", "--query_id", evil)
going = subprocess.Popen(["clickhouse", "client", "--port", PORT, "--query_id", f"{D}-going", "-q", f"SELECT sleepEachRow(0.5), '{SECRET}' FROM numbers(200) SETTINGS max_block_size = 1, function_sleep_max_microseconds_per_block = 0 FORMAT Null"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
time.sleep(1)
run("beside", f"SELECT count() FROM {D}.visits WHERE user_id = 9")
theirs("SYSTEM FLUSH LOGS")
logs = theirs("SELECT name FROM system.tables WHERE database = 'system' AND name LIKE '%_log'").split()

out = autopsy("scan")
has("scan", out, r"Sent by +ClickHouse client on \S+ \([0-9a-f.:]+\), native protocol\n", r"Ended +finished", r"Took ", r"Others +4 runs of the same shape in the [^,]*before it", r"this run .*usually", r"CPU +this run .*usually", r"Chosen +(\d+) of \1 parts", rf"{D}.visits: MergeTree, 1\.0M rows, .*sorted by \(user_id, day\); one partition per toYYYYMM\(day\); columns read: .*city",
    r"primary key not used: (\d+) of \1 granules", r"max_threads=2", rf"FROM {D}.visits WHERE city != \?", r"Goes back +to 20\d\d-", r"MEANWHILE", r"NOT CHECKED", r"text for a value")
out = autopsy("key")
has("key", out, r"primary key \(user_id, day\): \d+ of \d+ granules", r"\(user_id in \[\?, \?\]\)", r"index by_email \(bloom_filter")
check("values with --values", SECRET in autopsy("key", "--values") and "user_id in [7, 7]" in autopsy("key", "--values"))
for name, step in [("group", "Aggregating"), ("join", "Join|Aggregating")]:
    out = autopsy(name)
    has(name, out, r"failed with MEMORY_LIMIT_EXCEEDED", r"Hit +the limit for one query: would use [\d.]+ MiB, the limit was 38.15 MiB", r"its own limit was 38.1 MiB \(max_memory_usage\)", r"Spilled")
    if "processors_profile_log" in logs: has(name, out, rf"({step}).*rows? in|has nothing for this run")
has("spill", autopsy("spill"), r"Spilled +GROUP BY: .* went to disk", r"max_bytes_before_external_group_by 4.8 MiB")
has("user", autopsy("user"), r"the limit for all queries of the user together")
has("late", autopsy("late"), r"failed with TIMEOUT_EXCEEDED", r"numbers\(\)")
has("throw", autopsy("throw"), r"failed with FUNCTION_THROW_IF_VALUE_IS_NON_ZERO")
check("what an error said", f"{SECRET} in an error" in autopsy("throw", "--values"))
has("insert", autopsy("insert"), r"Kind +Insert", r"Wrote +1.0K rows")
syntax = theirs(f"SELECT query_id FROM system.query_log WHERE type = 'ExceptionBeforeStart' AND query LIKE 'SELEC %{D}' LIMIT 1 FORMAT TSVRaw").strip()
has("syntax", autopsy(syntax, whole=True), r"before it began to run with SYNTAX_ERROR", r"held back")
for name in ["scalar", "view"]:
    has(name, autopsy(name), r"EXPLAIN\): (\S+: )?it has a subquery that EXPLAIN would run for real")
has("from", autopsy("from"), r"without the SETTINGS of the query", r"primary key \(user_id\)")
has("odd", autopsy("odd"), r"`od.d na'me`: MergeTree, 1 row", r"columns read: `a b`", r"by EXPLAIN")
out = autopsy("again")
has("the same thing three times", out, rf"{D}.known: View: SELECT id FROM {D}.users WHERE name != \?", rf"{D}.users ×3: primary key")
if "processors_profile_log" in logs: has("the same step three times", out, rf"FillingRightJoinSide of {D}.users ×3: .* rows in each|has nothing for this run", r"include waiting for a CPU|has nothing for this run")
# On a Mac ClickHouse may not say how many cores there are.
cores = r" of \d+" if sys.platform == "linux" else r"(?: of \d+)?"
if "metric_log" in logs: has("the machine", out, rf"ClickHouse used [<\d.]+{cores} cores on average|ClickHouse used .*its log begins|busy the server was.*has nothing", r"up for .* when it began|had been up.*has nothing")
for name in ["comment", "param"]: autopsy(name)
out = autopsy(evil, whole=True)
check("an odd ID", "\x1b" not in out and r"\x1b[31m" in out and "finished" in out, repr(out))
for _ in range(2): theirs("SELECT sleep(0.2)", "--user", f"{D}_none")
has("still running", autopsy("going"), r"still running", r"ended in the last seconds")
out = autopsy("beside")
# One that begins in the same second in which another ends. The same for a mutation.
theirs(f"CREATE TABLE {D}.slow (n UInt64, m UInt64) ENGINE = MergeTree ORDER BY n SETTINGS index_granularity = 10, merge_max_block_size = 10, min_bytes_for_wide_part = 0; INSERT INTO {D}.slow SELECT number, 0 FROM numbers(1000); ALTER TABLE {D}.slow UPDATE m = sleepEachRow(0.1) WHERE 1")
for _ in range(50):
    mutated = theirs(f"SELECT toInt64((toFloat64(now64(6)) - elapsed) * 1e6) FROM system.merges WHERE database = '{D}' AND table = 'slow'").strip()
    if mutated: break
    time.sleep(0.2)
check("a mutation to look at", mutated)
began = theirs(f"SELECT query_start_time_microseconds FROM system.query_log WHERE query_id = '{D}-going' AND type = 'QueryStart' LIMIT 1").strip()
theirs(f"""CREATE TABLE system.{OLD}2 ENGINE = MergeTree PARTITION BY toYYYYMM(event_date) ORDER BY (event_date, event_time) AS SELECT * EXCEPT at REPLACE ('{D}-' || w AS query_id, '{D}-' || w AS initial_query_id, at AS event_time_microseconds, at AS event_time, toDate(at) AS event_date, at - INTERVAL 20 MILLISECOND AS query_start_time_microseconds, at - INTERVAL 20 MILLISECOND AS query_start_time)
FROM (SELECT *, arrayJoin(['before', 'just', 'after', 'merge']) AS w, if(w = 'merge', fromUnixTimestamp64Micro({mutated or 0} + 5000), toDateTime64('{began}', 6) + toIntervalMillisecond(transform(w, ['before', 'just', 'after'], [-1500, 5, 40], 0))) AS at FROM system.query_log WHERE query_id = '{D}-scan' AND type = 'QueryFinish')""")
for w in ["just", "after"]: has("one that began a moment before the end", autopsy(w), r"Still on +\d+ quer.* that had begun by its end \(± 0\.1s\)", rf"{D}-going +default: ")
has("a mutation that began a moment before the end", autopsy("merge"), r"Still on +\d+ merge.* that had begun by its end \(± 0\.1s\)", rf"{D}\.slow: mutation, ")
before = autopsy("before")
check("one that began after the end", f"{D}-going " not in before and f"{D}.slow" not in before, before)
theirs(f"KILL MUTATION WHERE database = '{D}' SYNC FORMAT Null; DROP TABLE {D}.slow SYNC")
theirs(f"DROP TABLE system.{OLD}2 SYNC")
has("a query beside it that still runs", out, r"Still on +\d+ quer.* that had begun by its end", rf"{D}-going +default: .* so far, CPU")
theirs(f"KILL QUERY WHERE query_id = '{D}-going' SYNC FORMAT Null")
going.wait()
theirs("SYSTEM FLUSH LOGS")
out = autopsy("going")
has("killed", out, r"failed with QUERY_WAS_CANCELLED", r"\d+ others overlapped it", rf"By user .*{D}_none 2 queries \(CPU ")
out = autopsy(f"{D}-scan", "--no-text", whole=True)
check("--no-text", "WHERE city" not in out and "--no-text leaves" in out, out)

# Values in keys, indexes and projections.
out = autopsy("keys") + autopsy("keys", "--no-text")
has("keys", out, r"sorted by \(concat\(k, \?\), n\); one partition per substring\(concat\(\?, k\), \?, \?\)", r"primary key \(concat\(k, \?\)")
check("keys with --values", f"sorted by (concat(k, '{SECRET}'), n)" in autopsy("keys", "--values"))
# A limit is known only from settings that were logged.
has("no settings", autopsy("mute"), r"its limit is not known, as the log has no settings for it")
has("other settings", autopsy("scan"), r"max_memory_usage is not among its logged settings, so it was the server's default")
for i, sql in enumerate(RISKY):
    out = autopsy(f"risky-{chr(97 + i)}")
    check(f"no EXPLAIN for {sql}", "(EXPLAIN): " in out and "by EXPLAIN on" not in out, out)
for user in ["few", "some"]: has(f"a row policy that {user} cannot see", autopsy("risky-g", "--user", f"{D}_{user}"), r"EXPLAIN\): a row policy of its tables: it has a subquery")
has("no table", autopsy("nothing-read"), r"the plan reads no table")

# Nothing that EXPLAIN did read a table.
theirs("SYSTEM FLUSH LOGS")
check("EXPLAIN reads next to nothing", int(theirs("SELECT max(read_rows) FROM system.query_log WHERE query_id LIKE 'slaughter-autopsy-%' AND query LIKE 'EXPLAIN%'") or 0) < 1000)
KINDS = ["Check", "Explain", "Select"]
check("EXPLAIN is in the database of the query, and nothing else is", theirs(f"SELECT DISTINCT current_database FROM system.query_log WHERE query_id LIKE 'slaughter-autopsy-%' AND event_time >= '{BEGAN}' AND query LIKE '%od.d na%' AND query_kind = 'Explain'").strip() == D)
# Its own queries have limits, but for the two that find out which this user has and takes.
loose = theirs(f"SELECT DISTINCT substring(query, 1, 100) FROM system.query_log WHERE query_id LIKE 'slaughter-autopsy-%' AND event_time >= '{BEGAN}' AND type != 'QueryStart' AND is_initial_query AND user = 'default' AND NOT (Settings['readonly'] = '1' AND toFloat64OrZero(Settings['max_execution_time']) BETWEEN 1 AND 60 AND toFloat64OrZero(Settings['max_memory_usage']) BETWEEN 1 AND 1e9) FORMAT TSVRaw").splitlines()
check("limits", len(loose) == 1 and "getSetting('readonly')" in loose[0], loose)
tight = theirs(f"SELECT count(), countIf(toFloat64OrZero(Settings['max_execution_time']) <= 5 AND toFloat64OrZero(Settings['max_bytes_to_read']) = 1e6) FROM system.query_log WHERE query_id LIKE 'slaughter-autopsy-%' AND event_time >= '{BEGAN}' AND type = 'QueryFinish' AND user = 'default' AND query_kind = 'Explain'").split()
check("tight limits for EXPLAIN", tight[0] == tight[1] != "0", tight)
# What is stricter stays, also when it is less than a second: cut to whole ones that would be no limit.
def explained(*args): return theirs(f"SELECT arrayStringConcat(arraySort(groupUniqArray(Settings['max_execution_time'] || ' ' || Settings['max_memory_usage'] || ' ' || Settings['max_bytes_to_read'])), ', '), count() FROM system.query_log WHERE query_id LIKE 'slaughter-autopsy-%' AND event_time_microseconds >= '{args[0]}' AND type != 'QueryStart' AND query_kind = 'Explain' FORMAT TSVRaw").strip()
for limits, want in [(["max_execution_time=0.8"], "0.8 500000000 1000000"), (["max_execution_time=2.5", "max_memory_usage=300000001"], "2.5 300000001 1000000")]:
    at = theirs("SELECT now64(6)").strip()
    out = autopsy("key", *[x for l in limits for x in ("--set", l)])
    theirs("SYSTEM FLUSH LOGS")
    check(f"EXPLAIN with {limits}", explained(at) == want + "\t1", explained(at) + "\n" + out)
loose = theirs(f"SELECT DISTINCT Settings['max_execution_time'] FROM system.query_log WHERE query_id LIKE 'slaughter-autopsy-%' AND event_time_microseconds >= '{at}' AND type != 'QueryStart'").split()
check("nothing looser than the connection", loose == ["2.5"], loose)
check("only reads", theirs("SELECT DISTINCT query_kind FROM system.query_log WHERE query_id LIKE 'slaughter-autopsy-%' ORDER BY 1").split() == KINDS, theirs("SELECT DISTINCT query_kind FROM system.query_log WHERE query_id LIKE 'slaughter-autopsy-%'"))

# An older table of the log, with a column less, another type and another list of kinds.
theirs(f"""CREATE TABLE system.{OLD} ENGINE = MergeTree PARTITION BY toYYYYMM(event_date) ORDER BY (event_date, event_time) AS
SELECT * EXCEPT (peak_threads_usage, type, exception_code, user) REPLACE (concat(query_id, '-old') AS query_id, event_date - 20 AS event_date, event_time - 20 * 86400 AS event_time, event_time_microseconds - INTERVAL 20 DAY AS event_time_microseconds, query_start_time_microseconds - INTERVAL 20 DAY AS query_start_time_microseconds, toFixedString(unhex('31323334353637383930313233343536'), 16) AS address),
CAST(toInt8(type), 'Enum8(\\'QueryStart\\' = 1, \\'QueryFinish\\' = 2, \\'ExceptionBeforeStart\\' = 3, \\'Other\\' = 4)') AS type, toInt64(exception_code) AS exception_code, toString(user) AS user
FROM (SELECT * FROM system.query_log WHERE query_id = '{D}-scan')""")
# What a server at home does not do: wait long for a CPU, read from object storage, have a long name.
CLOUD = "c-x-server-86abbyt-0.c-x-server-headless.ns-x.svc.cluster.local"
def made(name, ago_us, events, more=""):
    theirs(f"""INSERT INTO system.{OLD} SELECT * REPLACE ('{CLOUD}' AS hostname, '{D}-{name}' AS query_id, '{D}-{name}' AS initial_query_id, event_time - intDiv({ago_us}, 1000000) AS event_time, toDate(event_time - intDiv({ago_us}, 1000000)) AS event_date,
event_time_microseconds - toIntervalMicrosecond({ago_us}) AS event_time_microseconds, query_start_time_microseconds - toIntervalMicrosecond({ago_us}) AS query_start_time_microseconds, mapUpdate(ProfileEvents, CAST(map({events}), 'Map(LowCardinality(String), UInt64)')) AS ProfileEvents{more}) FROM (SELECT * FROM system.{OLD} WHERE query_id = '{D}-scan-old' AND toInt8(type) = 2)""")
for i in range(3): made(f"usual{i}", (i + 10) * 1_000_000, "'OSCPUWaitMicroseconds', 8300000, 'CachedReadBufferReadFromSourceBytes', 3145728, 'QueryPlanOptimizeMicroseconds', 5000")
made("cloud", 0, "'OSCPUWaitMicroseconds', 41000000, 'CachedReadBufferReadFromSourceBytes', 1288490188, 'QueryPlanOptimizeMicroseconds', 90000, 'ExternalJoinWritePart', 130", ", mapUpdate(Settings, CAST(map('max_memory_usage', '0'), 'Map(LowCardinality(String), String)')) AS Settings")
made("big", 1_500_000, "'OSCPUVirtualTimeMicroseconds', 7000000", ", 13000000000 AS memory_usage, cityHash64('big') AS normalized_query_hash")
made("named", 0, "'ContextLockWaitMicroseconds', 60000000", f", '' AS client_name, 'demo/1.0 lib-x/2 {SECRET}@example.com (someone@example.com (x64) {SECRET} \\\\) {SECRET} ) {SECRET} (cut {SECRET}' AS http_user_agent, 2 AS interface, '\x1b[31mbox' AS client_hostname")
out = autopsy("named")
has("what a program says about itself", out, r"Sent by +demo/1\.0 lib-x/2 on \\x1b\[31mbox, HTTP \(--values shows all that it says about itself\)", r"1m00s waiting for locks \(summed over")
check("the rest of it stays on the server", SECRET not in out and "example.com" not in out, out)
check("unless it is asked for", f"(someone@example.com (x64) {SECRET} " in autopsy("named", "--values"))
where = "merge('system', '^query_log(_[0-9]+)?$') WHERE toInt8(type) = 2"
check("the query for IDs in the docs", all(where.split(" WHERE ")[0] in open(f).read().replace("\\$", "$") and "toInt8(type) = 2" in open(f).read() for f in ("docs/diagnose.md", "cli/skill/slaughter/SKILL.md")) and theirs(f"SELECT count() FROM {where} AND query_id = '{D}-cloud'").strip() == "1")
out = autopsy("cloud")
has("a server in the cloud", out, r"on c-x-server-86abbyt-0(,|\n)", r"MEANWHILE ON c-x-server-86abbyt-0\n", r"Sent by +ClickHouse client on \S+, native protocol\n", r"3 runs of the same shape in the 7 days before it|which is as far as the query log goes", r"this run waited 41\.\ds for a CPU \(summed over its (?:\d+ )?threads\), usually 8\.3s", r"Planning +this run \d+ms, usually", r"Uncached +this run got 1\.2 GiB from object storage, usually 3\.0 MiB",
    r"JOIN: 130 files opened to write to, and nothing was written", r"it had no limit of its own \(max_memory_usage 0\)", rf"Before +{D}-big of default ended 1\.\ds before the run began, with 12\.1 GiB at its peak")
check("no long name", "svc.cluster" not in out, out)
# That server does not answer now, so nobody knows what still runs there.
has("a server that is gone", out, r"queries that ran then and still do: c-x-server-86abbyt-0 is not among the servers that answer now", r"merges that went on then and still do: c-x-server-86abbyt-0 is not among")
check("nothing said of a server that is gone", "still runs" not in out.split("NOT CHECKED")[0] and "still goes on" not in out.split("NOT CHECKED")[0], out)
theirs(f"ALTER TABLE system.{OLD} DELETE WHERE query_id != '{D}-scan-old' SETTINGS mutations_sync = 2")
out = autopsy("scan-old")
has("an older table", out, r"20d\d\dh ago", r"Ended +finished", r"primary key not used", r"as they are now, 20d", r"Goes back +to")
# It never says that there is nothing while there is something. The steps are written once the client has the whole
# result, which can take it long. And a table with the engine Memory is not in system.parts, so nobody knows its days.
STEP = f"SELECT * REPLACE ('{D}-WHO' AS query_id, toDate(at) AS event_date, at AS event_time, toDateTime64(at, 6) AS event_time_microseconds, 5000000 AS elapsed_us) FROM (SELECT *, assumeNotNull((SELECT max(event_time) + LATER FROM system.{OLD} WHERE query_id = '{D}-scan-old')) AS at FROM system.processors_profile_log WHERE query_id = '{D}-scan')"
def steps(who, later): return "SELECT * EXCEPT at FROM (" + STEP.replace("WHO", who).replace("LATER", str(later)) + ")"
if "processors_profile_log" in logs:
    has("no steps", autopsy("scan-old"), r"processors_profile_log has nothing for this run")
    made("patient", 0, "'SelectedRows', 1", ", 7200000 AS query_duration_ms")
    theirs(f"CREATE TABLE system.{STEPS} ENGINE = MergeTree PARTITION BY toYYYYMM(event_date) ORDER BY (event_date, event_time) AS {steps('patient', 7199)}")
    theirs(f"CREATE TABLE system.{STEPS}1 ENGINE = Memory AS {steps('scan-old', 0)}")
    theirs(f"ALTER TABLE system.{STEPS} UPDATE hostname = '{CLOUD}' WHERE 1 SETTINGS mutations_sync = 2")
    has("steps written two hours later", autopsy("patient"), r"BIGGEST STEPS[\s\S]*AggregatingTransform[\s\S]*WHERE THE TIME")
    has("steps in a table whose days nobody knows", autopsy("scan-old"), r"BIGGEST STEPS[\s\S]*AggregatingTransform[\s\S]*WHERE THE TIME")
theirs(f"CREATE TABLE system.{OLD}1 ENGINE = Memory AS SELECT * REPLACE ('{D}-lost' AS query_id, '{D}-lost' AS initial_query_id) FROM (SELECT * FROM system.{OLD} WHERE query_id = '{D}-scan-old')")
theirs(f"INSERT INTO system.{OLD}1 SELECT * REPLACE ('{D}-lost-before' AS query_id, event_time - 3600 AS event_time, toDate(event_time - 3600) AS event_date, event_time_microseconds - INTERVAL 1 HOUR AS event_time_microseconds) FROM system.{OLD}1")
has("a query in a table whose days nobody knows", autopsy("lost"), r"Ended +finished", r"1 run of the same shape in the (day|7 days|\S+) before it.*, none failed", r"CPU +this run .*usually")
theirs(f"DROP TABLE system.{OLD}1 SYNC")
# With a plain condition, it does not go through all the tables of the server.
theirs("SYSTEM FLUSH LOGS")
check("reads few tables", 0 < int(theirs(f"SELECT max(read_rows) FROM system.query_log WHERE query_id LIKE 'slaughter-autopsy-%' AND toInt8(type) = 2 AND event_time >= '{BEGAN}' AND query LIKE '%FROM system.tables%'") or 0) <= 10)

theirs(f"ALTER TABLE system.{OLD} DELETE WHERE toInt8(type) != 1 SETTINGS mutations_sync = 2")
has("no end", autopsy("scan-old"), r"the log has its start and no end", r"started again since", r"how it ended, and its time, memory and rows")

out = autopsy("nothing", code=1)
has("unknown", out, r"the query log has no query .*-nothing\. It goes back to 20\d\d-.*\(20d", r"There can be gaps")

# A part of the search is too much for a limit: it says so where it says that there is nothing, also for the query
# that another is a part of, and for what else it looks for. Where the log has no index for the ID, as in ClickHouse
# 26.1, today has to be read whole, so the limit is a bit more than that, and yesterday is more than the limit.
most = int(theirs("SELECT count() FROM system.query_log WHERE event_date = today()")) + 10000
theirs(f"""CREATE TABLE system.{OLD}2 ENGINE = MergeTree PARTITION BY event_date ORDER BY (event_date, event_time) SETTINGS index_granularity = 100 AS SELECT * EXCEPT number REPLACE ('{D}-' || toString(number) || 'z' AS query_id, event_time - 86400 AS event_time, toDate(event_time - 86400) AS event_date, event_time_microseconds - INTERVAL 1 DAY AS event_time_microseconds, query_start_time_microseconds - INTERVAL 1 DAY AS query_start_time_microseconds)
FROM (SELECT *, arrayJoin(range({most + 10000})) AS number FROM system.query_log WHERE query_id = '{D}-scan' AND type = 'QueryFinish')""")
few = ["--set", f"max_rows_to_read={most}"]
theirs(f"INSERT INTO system.{OLD}2 SELECT * REPLACE ('{D}-yesterday' AS query_id) FROM (SELECT * FROM system.{OLD}2 WHERE query_id = '{D}-5z')")
out = autopsy("yesterday", *few, code=1)
has("one of a day that is too much", out, r"(the part of the query log that could be read has no query \S+-yesterday, and it may be in the rest\. Not searched|as none of it could be searched): .*the query log of 1 day ago: TOO_MANY_ROWS")
check("one of a day that is too much, as if there were none", "the query log has no query" not in out, out)
theirs(f"INSERT INTO system.{OLD} SELECT * REPLACE ('{D}-part' AS query_id, 0 AS is_initial_query, '{D}-yesterday' AS initial_query_id, now() AS event_time, today() AS event_date, now64(6) AS event_time_microseconds, now64(6) AS query_start_time_microseconds) FROM (SELECT * FROM system.{OLD} WHERE query_id = '{D}-scan-old') LIMIT 1")
out = autopsy("part", *few)
has("a part of one of a day that is too much", out, r"part of, \S+-yesterday: (the part of the query log that could be read|what could be read, which is nothing of the query log,) does not have it", r"the query log of 1 day ago: TOO_MANY_ROWS")
# Last, as ClickHouse remembers where it found something, and then it reads less.
out = autopsy("yesterday")
has("one of yesterday", out, r"Ended +finished", r"up for|its log begins", r"none that had begun by its end still runs|Still on")
check("one name for one server", len(set(re.findall(r" ago\) on ([^,;\s]+)", out))) == 1, out)
# Times are the same whatever type a table has for them.
for name, page in shown: check(f"no microseconds for {name}", not re.search(r"\d\d:\d\d:\d\d\.\d{4,}", page), page)
theirs(f"DROP TABLE system.{OLD}2 SYNC; ALTER TABLE system.{OLD} DELETE WHERE query_id = '{D}-part' SETTINGS mutations_sync = 2")
# If it cannot find out which limits hold, it says so and leaves EXPLAIN out. Here something between the two changes
# the name of a setting to one that does not exist.
def pump(a, b):
    try:
        while data := a.recv(65536): b.sendall(data.replace(b"getSetting('max_bytes_to_read')", b"getSetting('max_bytes_to_nope')"))
    except OSError: pass
    for x in (a, b):
        try: x.shutdown(socket.SHUT_RDWR)
        except OSError: pass
def serve(l):
    while True:
        a, _ = l.accept()
        b = socket.create_connection(("127.0.0.1", int(PORT)))
        for x in ((a, b), (b, a)): threading.Thread(target=pump, args=x, daemon=True).start()
between = socket.create_server(("127.0.0.1", 0))
threading.Thread(target=serve, args=(between,), daemon=True).start()
at = theirs("SELECT now64(6)").strip()
for args, words in [(["autopsy", f"{D}-key"], [r"which limits hold for the queries of this page \(\S+\), so they had none", r"EXPLAIN\): the limits for it are not known"]), (["drain", "5m"], [r"Could not find out which limits"]), (["top", "--trouble", "--once"], [r"Could not check .*which limits this user's queries have"])]:
    r = subprocess.run([OURS[0], "--port", str(between.getsockname()[1]), *args], capture_output=True, text=True, timeout=120)
    check(f"exit code of {args} without its limits", r.returncode == 0, r.stderr)
    has(f"{args} without its limits", r.stdout + r.stderr, *words)
theirs("SYSTEM FLUSH LOGS")
rest = theirs(f"SELECT DISTINCT Settings['readonly'] FROM system.query_log WHERE match(query_id, '^slaughter-(autopsy|drain|top)-') AND event_time_microseconds >= '{at}' AND type = 'QueryFinish' AND is_initial_query AND query NOT LIKE '%UInt64(1) AS n%'").split()
check("still readonly without its limits", rest == ["1"], rest)

# ClickHouse leaves out a table that someone may not read, and says nothing.
out = autopsy("scan-old", "--user", f"{D}_log", code=1)
has("a table that this user may not read", out, r"the part of the query log that could be read has no query", rf"Not searched: .*tables of system.query_log(, such as older ones like system.query_log_0,)? that this user may not read")
# A limit that cuts an answer short is not to look like nothing.
out = autopsy("scan", "--user", f"{D}_break", code=1)
has("a limit that says nothing", out, r"(cannot tell if the query log has the query \S+-scan, as none of it could be searched: |the part of the query log that could be read has no query \S+-scan, and it may be in the rest. Not searched: )the query log of today: TOO_MANY_ROWS")
has("settings that are fixed", autopsy("key", "--user", f"{D}_fixed"), r"primary key \(user_id, day\)")
out = autopsy("key", "--user", f"{D}_cut")
has("a limit that can cut an answer short", out, r"this user has timeout_overflow_mode = break, and may not change that", r"EXPLAIN\): whether it only plans could not be checked for sure")
check("no 'none' without a word of that", not re.search(r"none that had begun|(query log|system\.\w+) has no", out), out)
has("readonly = 2", autopsy("key", "--user", f"{D}_two"), r"primary key \(user_id, day\)")
out = autopsy("scan", "--user", f"{D}_few")
has("without some of the logs", out, r"Took ", r"this run .*usually", r"MEANWHILE")
for log in ["processors_profile_log", "metric_log", "asynchronous_metric_log"]:
    if log in logs: has("without some of the logs", out, rf"\(system.{log}\): this user may not read|tables of system.{log}, .*that this user may not read")

# Someone who may read only the log, and someone who may not even do that.
out = autopsy("scan", "--user", f"{D}_log")
has("only the log", out, r"Took ", r"this run .*usually", r"other servers: asking all replicas failed", r"NOT CHECKED[\s\S]*EXPLAIN")
if "part_log" in logs: has("only the log", out, r"part_log")
out = autopsy("key", "--user", f"{D}_all")
has("readonly", out, r"primary key \(user_id, day\)")
check("nothing missing for readonly", "ACCESS_DENIED" not in out and "may not" not in out and "READONLY" not in out, out)
has("no permission", autopsy("scan", "--user", f"{D}_none", code=1), rf"cannot read the query log.*GRANT SELECT ON system.query_log TO {D}_none")

out = autopsy("scan", "--agent", "claude")
check("short for an agent", len(out) < 6000 and "\n\n" not in out and "NOT CHECKED" in out, len(out))
r = subprocess.run(OURS + ["autopsy"], capture_output=True, text=True)
check("without an ID", r.returncode == 1 and "takes the ID of one query" in r.stderr, r.stderr)
for name, out in shown: check(f"no value in the output for {name}", SECRET not in out, out)

print(f"{failed} failed" if failed else "all good")
sys.exit(1 if failed else 0)
