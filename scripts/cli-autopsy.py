#!/usr/bin/env python3
"""Runs queries that are slow, fail, are stopped or run out of memory, and checks what `slaughter autopsy` says about
each: the facts, no value that it should hide, and what it could not see. Usage: cli-autopsy.py [PORT]
It makes older tables of the query log in the database `system`, so only for a test server."""
import atexit, os, re, subprocess, sys, time

PORT = sys.argv[1] if len(sys.argv) > 1 else "9000"
OURS = [os.path.dirname(os.path.dirname(os.path.abspath(__file__))) + "/bin/slaughter", "--port", PORT]
# Letters only, as ClickHouse takes long names with digits for values.
D = "autopsy_py_" + "".join(chr(97 + b % 26) for b in os.urandom(8))
OLD = f"query_log_{os.getpid()}"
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

def cleanup(): theirs(f"DROP DATABASE IF EXISTS {D} SYNC; DROP TABLE IF EXISTS system.{OLD} SYNC; DROP USER IF EXISTS {D}_log, {D}_none, {D}_all", ok=False)
atexit.register(cleanup)
theirs(f"""CREATE DATABASE {D};
CREATE TABLE {D}.visits (user_id UInt64, day Date, city String, email String, INDEX by_email email TYPE bloom_filter GRANULARITY 1) ENGINE = MergeTree PARTITION BY toYYYYMM(day) ORDER BY (user_id, day);
INSERT INTO {D}.visits SELECT number % 50000, toDate('2026-01-01') + number % 90, ['Athens', 'Berlin'][number % 2 + 1], concat('{SECRET}', toString(number)) FROM numbers(1000000);
CREATE TABLE {D}.`od.d na'me` (`a b` UInt64) ENGINE = MergeTree ORDER BY `a b`;
INSERT INTO {D}.`od.d na'me` VALUES (1);
CREATE VIEW {D}.careful AS SELECT * FROM {D}.visits WHERE user_id = (SELECT max(user_id) FROM {D}.visits);
CREATE USER {D}_log SETTINGS readonly = 1; GRANT SELECT ON system.query_log TO {D}_log;
CREATE USER {D}_none SETTINGS readonly = 1;
CREATE USER {D}_all SETTINGS readonly = 1; GRANT SELECT ON *.* TO {D}_all; GRANT READ ON REMOTE TO {D}_all""")

SCAN = f"SELECT count() FROM {D}.visits WHERE city != '{SECRET}' AND NOT ignore(email)"
for _ in range(4): theirs(SCAN)
run("scan", SCAN, "--max_threads", "3", "--log_comment", SECRET)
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
run("from", f"SELECT count() FROM (SELECT * FROM {D}.visits WHERE user_id = 5) SETTINGS max_threads = 2")
run("odd", f"SELECT `a b` FROM `od.d na'me` WHERE `a b` = 1", "--database", D)
run("comment", f"/* {SECRET} */ SELECT 1 -- {SECRET}\n, '{SECRET}' AS x")
run("param", f"SELECT count() FROM {D}.visits WHERE city = {{c:String}}", "--param_c", SECRET)
evil = f"{D}' OR 1=1 --`\"\\ \x1b[31m"
theirs(f"SELECT '{SECRET}'", "--query_id", evil)
going = subprocess.Popen(["clickhouse", "client", "--port", PORT, "--query_id", f"{D}-going", "-q", f"SELECT sleepEachRow(0.5), '{SECRET}' FROM numbers(200) SETTINGS max_block_size = 1, function_sleep_max_microseconds_per_block = 0 FORMAT Null"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
time.sleep(1)
theirs("SYSTEM FLUSH LOGS")
logs = theirs("SELECT name FROM system.tables WHERE database = 'system' AND name LIKE '%_log'").split()

out = autopsy("scan")
has("scan", out, r"Ended +finished", r"Took ", r"Others +4 runs of the same shape", r"this run .*usually", r"Chosen +(\d+) of \1 parts", rf"{D}.visits: MergeTree, 1\.0M rows, .*sorted by \(user_id, day\); one partition per toYYYYMM\(day\); columns read: .*city",
    r"primary key not used: (\d+) of \1 granules", r"max_threads=3", rf"FROM {D}.visits WHERE city != \?", r"Goes back +to 20\d\d-", r"MEANWHILE", r"NOT CHECKED", r"add up|log_comment")
out = autopsy("key")
has("key", out, r"primary key \(user_id, day\): \d+ of \d+ granules", r"\(user_id in \[\?, \?\]\)", r"index by_email \(bloom_filter")
check("values with --values", SECRET in autopsy("key", "--values") and "user_id in [7, 7]" in autopsy("key", "--values"))
for name, step in [("group", "Aggregating"), ("join", "Join|Aggregating")]:
    out = autopsy(name)
    has(name, out, r"failed with MEMORY_LIMIT_EXCEEDED", r"Hit +the limit for one query: would use [\d.]+ MiB, the limit was 38.15 MiB", r"max_memory_usage 38.1 MiB", r"Spilled")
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
    has(name, autopsy(name), r"EXPLAIN\): it has a subquery that EXPLAIN would run for real")
has("from", autopsy("from"), r"without the SETTINGS of the query", r"primary key \(user_id\)")
has("odd", autopsy("odd"), r"`od.d na'me`: MergeTree, 1 row", r"columns read: `a b`", r"by EXPLAIN")
for name in ["comment", "param"]: autopsy(name)
out = autopsy(evil, whole=True)
check("an odd ID", "\x1b" not in out and r"\x1b[31m" in out and "finished" in out, repr(out))
has("still running", autopsy("going"), r"still running", r"have not ended yet")
theirs(f"KILL QUERY WHERE query_id = '{D}-going' SYNC FORMAT Null")
going.wait()
theirs("SYSTEM FLUSH LOGS")
has("killed", autopsy("going"), r"failed with QUERY_WAS_CANCELLED")
out = autopsy(f"{D}-scan", "--no-text", whole=True)
check("--no-text", "WHERE city" not in out and "--no-text leaves" in out, out)

# Nothing that EXPLAIN did read a table.
theirs("SYSTEM FLUSH LOGS")
check("EXPLAIN reads next to nothing", int(theirs("SELECT max(read_rows) FROM system.query_log WHERE query_id LIKE 'slaughter-autopsy-%' AND query LIKE 'EXPLAIN%'") or 0) < 1000)
check("only reads", theirs("SELECT DISTINCT query_kind FROM system.query_log WHERE query_id LIKE 'slaughter-autopsy-%' ORDER BY 1").split() == ["Explain", "Select", "Use"], theirs("SELECT DISTINCT query_kind FROM system.query_log WHERE query_id LIKE 'slaughter-autopsy-%'"))

# An older table of the log, with a column less, another type and another list of kinds.
theirs(f"""CREATE TABLE system.{OLD} ENGINE = MergeTree PARTITION BY toYYYYMM(event_date) ORDER BY (event_date, event_time) AS
SELECT * EXCEPT (peak_threads_usage, type, exception_code, user) REPLACE (concat(query_id, '-old') AS query_id, event_date - 20 AS event_date, event_time - 20 * 86400 AS event_time, event_time_microseconds - INTERVAL 20 DAY AS event_time_microseconds, query_start_time_microseconds - INTERVAL 20 DAY AS query_start_time_microseconds),
CAST(toInt8(type), 'Enum8(\\'QueryStart\\' = 1, \\'QueryFinish\\' = 2, \\'ExceptionBeforeStart\\' = 3, \\'Other\\' = 4)') AS type, toInt64(exception_code) AS exception_code, toString(user) AS user
FROM (SELECT * FROM system.query_log WHERE query_id = '{D}-scan')""")
out = autopsy("scan-old")
has("an older table", out, r"20d\d\dh ago", r"Ended +finished", r"primary key not used", r"after it began", r"Goes back +to")
theirs(f"ALTER TABLE system.{OLD} DELETE WHERE toInt8(type) != 1 SETTINGS mutations_sync = 2")
has("no end", autopsy("scan-old"), r"the log has its start and no end", r"started again since", r"how it ended, and its time, memory and rows")

out = autopsy("nothing", code=1)
has("unknown", out, r"there is no query .*-nothing in the log, which goes back to 20\d\d-.*\(20d", r"There can be gaps")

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
