#!/usr/bin/env python3
"""Writes logs of its own for three days in 2020, as ClickHouse leaves them when it renames them, and checks what
`slaughter drain` makes of them. Then some real queries. Usage: cli-drain.py [PORT]"""
import atexit, os, random, re, subprocess, sys

PORT = sys.argv[1] if len(sys.argv) > 1 else "9000"
OURS = [os.path.dirname(os.path.dirname(os.path.abspath(__file__))) + "/bin/slaughter", "--port", PORT]
# Without digits, as names that look like a hash are left out of the text of a query. Some others are too.
D = "drain_py_" + "".join(random.choice("ghijklmnop") for _ in range(10))
N = 900_000 + os.getpid() % 90_000
SECRET = "swordfish"
os.environ.pop("SLAUGHTER_AGENT", None)

failed = []
def check(name, ok, why=""):
    if not ok:
        failed.append(name)
        print("FAILED", name, str(why)[:1500])

def theirs(sql, ok=True):
    r = subprocess.run(["clickhouse", "client", "--port", PORT, "-n", "--log_comment", D], input=sql, capture_output=True, text=True)
    if ok and r.returncode:
        sys.exit(f"{sql[:300]}\n{r.stderr[:600]}")
    return r.stdout

def drain(*args, code=0):
    r = subprocess.run(OURS + ["drain", *args], capture_output=True, text=True)
    check(f"exit code of {args}", r.returncode == code, r.stderr[:300])
    return r.stdout + r.stderr

def line(out, *words):
    """The first line with all of these."""
    return next((l for l in out.split("\n") if all(w in l for w in words)), "")

MADE = [f"system.{t}_{N + i}" for t in ("query_log", "part_log", "metric_log", "asynchronous_metric_log") for i in (0, 1)] + [f"system.query_log_{N + 2}"]
theirs(f"CREATE DATABASE {D}")
atexit.register(lambda: theirs(f"DROP DATABASE IF EXISTS {D} SYNC; DROP USER IF EXISTS {D}_u;" + "".join(f"DROP TABLE IF EXISTS {t} SYNC;" for t in MADE), False))

# Two servers at a time, for which four machines take turns. There are no queries on the second day. Each has 4 CPUs
# of the 64 of its machine.
T0 = "toDateTime('2020-03-10 00:00:00', serverTimezone())"
TYPES = "'QueryStart' = 1, 'QueryFinish' = 2, 'ExceptionBeforeStart' = 3, 'ExceptionWhileProcessing' = 4"
SERVERS = "arrayJoin([('a', 0), ('b', 0), ('a', 24), ('c', 24), ('c', 48), ('d', 48)])"
KEY = "ENGINE = MergeTree PARTITION BY toYYYYMM(event_date) ORDER BY (event_date, event_time)"
def query_log(i, types, extra, privileges):
    return f"""CREATE TABLE system.query_log_{N + i} (hostname LowCardinality(String), type Enum8({types}), event_date Date, event_time DateTime, query_duration_ms UInt64, read_bytes UInt64, read_rows UInt64, result_rows UInt64, memory_usage UInt64, query String,
        normalized_query_hash UInt64, query_kind LowCardinality(String), tables Array(LowCardinality(String)), exception_code Int32, is_initial_query UInt8, query_id String, initial_query_id String, initial_user {extra},
        client_name String, http_user_agent String, log_comment String, ProfileEvents Map(LowCardinality(String), UInt64){', used_privileges Array(LowCardinality(String))' if privileges else ''}) {KEY};"""
def queries(i, hours, rows):
    """Rows for each hour that a server has queries: type, minute, ms, bytes, memory, query, hash, kind, tables, code, first, id, user, client, CPU seconds."""
    names = "type, m, query_duration_ms, read_bytes, memory_usage, query, normalized_query_hash, query_kind, tables, exception_code, is_initial_query, id, initial_user, client_name, cpu"
    all = " UNION ALL ".join("SELECT " + ", ".join(f"{v} AS {n}" for v, n in zip(r, names.split(", "))) for r in rows)
    return f"""INSERT INTO system.query_log_{N + i} (hostname, type, event_date, event_time, query_duration_ms, read_bytes, read_rows, result_rows, memory_usage, query, normalized_query_hash, query_kind, tables, exception_code, is_initial_query, query_id, initial_query_id, initial_user, client_name, ProfileEvents)
        SELECT s.1, type, toDate(at), {T0} + (s.2 + h) * 3600 + m * 60 AS at, query_duration_ms, read_bytes, intDiv(read_bytes, 1024), 10, memory_usage + h, query, normalized_query_hash, query_kind, tables, exception_code, is_initial_query, concat(id, if(is_initial_query, '', '-part'), if(id LIKE '%-', concat(s.1, toString(s.2 + h)), '')), concat(id, if(id LIKE '%-', concat(s.1, toString(s.2 + h)), '')), initial_user, client_name, map('OSCPUVirtualTimeMicroseconds', toUInt64((cpu + h / 1000) * 1000000), 'Query', 1)
        FROM ({all}) AS q, (SELECT {SERVERS} AS s, arrayJoin(range(24)) AS h WHERE s.2 IN ({hours})) AS w;"""
GIB = 1 << 30
ROWS = [
    ("'QueryFinish'", 5, 1000, GIB, 100 << 20, f"'SELECT sum(x) FROM {D}.hot WHERE name = \\'{SECRET}\\''", 1, "'Select'", f"['{D}.hot']", 0, 1, "'heavy-'", "'app'", "'x'", 2100),
    ("'QueryStart'", 5, 0, 0, 0, "'only begun'", 9, "'Select'", f"['{D}.cold']", 0, 1, "'start-'", "'app'", "'x'", 5000),
    ("'QueryFinish'", 6, 20, 0, 8 * GIB, f"'INSERT INTO {D}.`it\\\\\\'s` SELECT * FROM {D}.fed'", 2, "'Insert'", f"['{D}.`it\\\\\\'s`', '{D}.fed']", 0, 1, "'load-'", "'etl'", "'slaughter/claude'", 1050),
    ("'QueryFinish'", 6, 900, 7 * GIB, 1 << 20, "'SELECT part'", 3, "'Select'", "['x.y']", 0, 0, "'heavy-'", "'app'", "'x'", 60),
    ("'QueryFinish'", 7, 5000, 0, 1 << 20, "'OPTIMIZE'", 4, "'Optimize'", f"['{D}.cold']", 0, 1, "'optimize-'", "'app'", "'x'", 60),
    ("'ExceptionWhileProcessing'", 8, 5, 0, 1 << 20, f"'SELECT greedy(\\'{SECRET}\\')'", 5, "'Select'", "[]", 241, 1, "'hungry-'", "'app\\x1b[31m'", "'x'", 1),
    ("'ExceptionBeforeStart'", 9, 5, 0, 0, f"'SELEC {SECRET}'", 6, "''", "[]", 62, 1, "'typo-'", "'app'", "'x'", 2),
    # Three small runs of the first for each big one of the second, which starts the same.
    *[("'QueryFinish'", 9, 5, 0, 1 << 20, f"'SELECT {'a_long_name, ' * 20} a'", 11, "'Select'", "['x.y']", 0, 1, "'made-'", "''", "'x'", 1)] * 3,
    ("'QueryFinish'", 9, 5, 0, GIB, f"'SELECT {'a_long_name, ' * 20} b'", 12, "'Select'", "['x.y']", 0, 1, "'mixed-'", "''", "'x'", 3.5),
    # Neither the most CPU nor the most memory is at the median.
    *[("'QueryFinish'", 10 + i, 5, 0, m << 20, "'SELECT three'", 13, "'Select'", "['x.y']", 0, 1, f"'{n}-'", "'odd'", "'x'", c) for i, (n, c, m) in enumerate([("low", 0.2, 3), ("mid", 1, 1), ("high", 4, 2)])],
    ("'QueryFinish'", 9, 5, 0, 900 * GIB, "'ours'", 7, "'Select'", "[]", 0, 1, "'slaughter-drain-1-1'", "'app'", "'x'", 9000),
]
theirs(f"""
CREATE TABLE {D}.hot (x UInt64, name String) ENGINE = MergeTree ORDER BY x SETTINGS min_bytes_for_wide_part = 0;
INSERT INTO {D}.hot SELECT number, randomString(1000) FROM numbers(30000);
CREATE TABLE {D}.cold (x UInt64) ENGINE = MergeTree ORDER BY x; INSERT INTO {D}.cold SELECT rand64() FROM numbers(2500000);
CREATE TABLE {D}.fed (x UInt64) ENGINE = MergeTree ORDER BY x; INSERT INTO {D}.fed SELECT rand64() FROM numbers(2000000);
CREATE TABLE {D}.`it's` (x UInt64) ENGINE = MergeTree ORDER BY x; INSERT INTO {D}.`it's` SELECT rand64() FROM numbers(1500000);
{query_log(0, TYPES, "LowCardinality(String)", True)}
{query_log(1, TYPES + ", 'Other' = 9", "String", False)}
{queries(0, "0", ROWS)}
{queries(1, "48", ROWS)}
ALTER TABLE system.query_log_{N} UPDATE used_privileges = ['SELECT(x) ON {D}.fed', 'INSERT(x) ON {D}.`it\\'s`', 'SELECT(x) ON {D}.`it\\'s`'] WHERE normalized_query_hash = 2 SETTINGS mutations_sync = 1;
CREATE TABLE system.part_log_{N} (hostname LowCardinality(String), event_type Enum8('NewPart' = 1, 'MergeParts' = 2, 'MutatePart' = 5), event_date Date, event_time DateTime, database LowCardinality(String), table String, size_in_bytes UInt64, peak_memory_usage UInt64, ProfileEvents Map(LowCardinality(String), UInt64)) {KEY};
INSERT INTO system.part_log_{N} SELECT s.1, t.1, toDate(at), {T0} + (s.2 + h) * 3600 + 500 AS at, t.3, t.4, {GIB}, t.5 * {GIB}, map('OSCPUVirtualTimeMicroseconds', toUInt64(t.2 * 1000000)) FROM (SELECT {SERVERS} AS s, arrayJoin(range(24)) AS h, arrayJoin([('NewPart', 9999, '{D}', 'fresh', 9), ('MergeParts', 300, '{D}', 'hot', 1), ('MergeParts', 100, 'system', 'text_log_7', 2), ('MergeParts', 40, 'system', 'text_log', 3), ('MutatePart', 40.1, '{D}', 'it\\'s', 1)]) AS t);
CREATE TABLE system.metric_log_{N} (hostname LowCardinality(String), event_date Date, event_time DateTime, ProfileEvent_OSCPUVirtualTimeMicroseconds UInt64, ProfileEvent_UserTimeMicroseconds UInt64, ProfileEvent_SystemTimeMicroseconds UInt64, CurrentMetric_MemoryTracking Int64) {KEY};
INSERT INTO system.metric_log_{N} SELECT s.1, toDate(at), {T0} + s.2 * 3600 + n * 10 AS at, if(n % 20 = 0, 40, 10) * 1000000 AS cpu, cpu, 0, if(n = 77, 15, 4) * {GIB} FROM (SELECT {SERVERS} AS s, arrayJoin(range(8640)) AS n);
CREATE TABLE system.asynchronous_metric_log_{N} (hostname LowCardinality(String), event_date Date, event_time DateTime, metric LowCardinality(String), value Float64) {KEY};
INSERT INTO system.asynchronous_metric_log_{N} SELECT s.1, toDate(at), {T0} + (s.2 + h) * 3600 + 60 AS at, m.1, m.2 FROM (SELECT {SERVERS} AS s, arrayJoin(range(24)) AS h, arrayJoin([('CGroupMaxCPU', 4.), ('OSIdleTime', 60.), ('OSUserTime', 4.), ('OSIdleTimeNormalized', 60 / 64), ('OSUserTimeNormalized', 4 / 64), ('OSMemoryTotal', 256. * {GIB}), ('CGroupMemoryTotal', 16. * {GIB})]) AS m);
""")
out = drain("2020-03-10", "2020-03-12")
top = out.split("\n\n")[1].split("\n")
# 144 hours of 4 CPUs, of which 10 or 40 seconds went every 10 seconds. The shares are of the 96 hours with queries.
check("the whole", top[0] == "CPU     28% of 2 servers with 4 CPUs each (4 machines in turn), 166 CPU-hours. In the busiest 1% of seconds 100%, on the busiest server", top)
check("its parts", top[1] == "        queries 79%, merges and mutations 10%, other work 10%", top)
check("memory", top[2] == "Memory  mostly 4.0 GiB, highest reading 15.0 GiB of 16.0 GiB each; 96 queries failed at a memory limit", top)
check("gaps", top[3] == "Of these 72h the logs have only, for each server on average: queries 48h.", top)
cpu, memory, users, merges = out.split("\n\n")[2:6]
check("the heaviest first", re.search(r"^ 63% +56\.0 +96 +1\.0s +34m16s +35m00s +96\.0 GiB +1\.0 GiB +1\.0M +10  app +(?:same|heavy-[a-d]\d+) +heavy-[a-d]\d+ +SELECT sum\(x\) FROM \S*hot WHERE name = \?$", cpu, re.M), cpu)
check("an agent", re.search(r"^ 31% +28\.0 +96 +20ms +17m\d+s +17m30s +0 B +0 B +0 +10  etl +claude  (?:same|load-[a-d]\d+) +load-[a-d]\d+ ", cpu, re.M), cpu)
check("a part of another", re.search(r"^  1% +1\.60 +96 .* heavy-[a-d]\d+ +part of a distributed query: SELECT part$", cpu, re.M), cpu)
check("queries that are alike", re.search(r"^ <1% +0\.17 +384 .* \(none\) +made-[a-d]\d+ +mixed-[a-d]\d+ +2 like it: SELECT a_long_name", cpu, re.M) and cpu.count("made-") == cpu.count("mixed-") == 1, cpu)
# Three in four took 1 second, and the others 3.5.
check("the typical run of those", re.search(r"^ .* +384 +5ms +1\.0s +3\.5s .* 2 like it: ", cpu, re.M), cpu)
check("a run of the median", re.search(r"^ .* +288 +5ms +1\.0s +4\.0s .*  odd +mid-[a-d]\d+ +high-[a-d]\d+ +SELECT three$", cpu, re.M), cpu)
check("neither the start of a query nor ours", "only begun" not in out and not re.search(r"\bours\b", out) and "900 GiB" not in out, out)
check("the biggest first", re.search(r"^ 8\.0 GiB +8\.0 GiB +96 +20ms  etl +claude  load-[a-d](23|71) ", memory.split("\n")[1]), memory)
check("a median of all runs", re.search(r"^ 1\.0 GiB +1\.0 MiB +384 .* 2 like it: ", memory, re.M), memory)
check("those that failed", re.search(r"^ 1\.0 MiB +1\.0 MiB +96 +96 +5ms  app.*hungry-", memory, re.M), memory)
check("users", re.search(r"^ 67% +59\.3 +288 +100% +96\.0 GiB +100 MiB  app$", users, re.M) and re.search(r"^ 31% +28\.0 +96 +0% +0 B +8\.0 GiB  etl +claude$", users, re.M), users)
check("merges by table", re.search(rf"^ 62% +12\.0 +144 +144 GiB +1\.0 GiB  {D}\.hot$", merges, re.M) and re.search(r"^ 29% +5\.60 +288 +288 GiB +3\.0 GiB  system logs  text_log 5\.60; most memory: text_log$", merges, re.M) and re.search(rf"^  8% +1\.60 +144 .*  {D}\.`it's`$", merges, re.M) and "fresh" not in merges, merges)
check("values stay on the server", SECRET not in out and "syntax error, --values" in out, out)
check("nothing that a terminal obeys", "\x1b" not in out)
check("values on request", f"name = '{SECRET}'" in drain("2020-03-10", "--values"))
bare = drain("2020-03-10", "--no-text")
check("no text", "sum(x)" not in bare and SECRET not in bare and f"Select  {D}.hot" in bare, bare)
tables = line(out, "DISK") + out.split("DISK", 1)[1]
for name, want in [("hot", "yes"), ("cold", "not in 48h"), ("fed", "yes"), ("`it's`", "not in 48h")]:
    l = line(tables, f"  {D}.{name}")
    # Others may have bigger tables on this server.
    if l: check(f"whether {name} was read", re.search(rf"  {want} +{D}\.", l), l)
if line(tables, f"{D}.hot"): check("the biggest column", re.search(rf"MiB +99% +1\.0x  name of {D}\.hot  String", tables), tables)
check("one day", "Of these 24h the logs have only, for each server on average: queries nothing." in drain("2020-03-11"), drain("2020-03-11"))
check("nobody took turns on the first day", "28% of 2 servers with 4 CPUs each, 55.2 CPU-hours" in drain("2020-03-10"), drain("2020-03-10")[:600])
one = drain("2020-03-10", "2020-03-12", "--rows", "1").split("\n\n")[2:6]
check("one of each with --rows 1", [len(re.findall(r"^.*(?:GiB|MiB|KiB| B) .*$", x, re.M)) for x in one] == [1, 1, 1, 1] and "all other queries" in one[0] and "all other tables" in one[3], one)
more = drain("2020-03-10", "2020-03-12", "--rows", "500").split("\n\n")[2]
check("more with --rows 500", more.count("\n") >= cpu.count("\n") and "all other queries" not in more, more)
for n in ("0", "501"): check(f"refuses --rows {n}", "takes 1 to 500" in drain("2020-03-10", "--rows", n, code=1))
out = drain("2015-01-01")
check("nothing", "The logs have nothing from that time." in out or "queries nothing" in out, out)
for args in (["5x"], ["0h"], ["h"], ["1h", "2h"], ["2020-02-30"], ["2020-13-01"], ["2020-03-12", "2020-03-10"], ["9999999d"], ["-1h"], ["now"], ["2020-03-10", "2020-03-11", "2020-03-12"]):
    check(f"refuses {args}", "drain takes a time" in subprocess.run(OURS + ["drain", "--", *args], capture_output=True, text=True).stderr, args)
check("not yet", "has not begun yet" in drain("2099-01-01", code=1))
short = subprocess.run(OURS + ["--agent", "claude", "drain", "2020-03-10", "2020-03-12"], capture_output=True, text=True).stdout
check("short for agents", max(map(len, short.split("\n"))) < 460, max(map(len, short.split("\n"))))
# What it asks itself has limits, which are not to cut an answer short without a word.
theirs("SYSTEM FLUSH LOGS", False)
own = theirs("SELECT count(), countIf(Settings['readonly'] = '1' AND toFloat64OrZero(Settings['max_execution_time']) BETWEEN 1 AND 60 AND toFloat64OrZero(Settings['max_memory_usage']) BETWEEN 1 AND 1e9) FROM system.query_log WHERE query_id LIKE 'slaughter-drain-%' AND event_time > now() - 60 AND type = 'QueryFinish' AND is_initial_query AND user = currentUser() AND query NOT LIKE '%getSetting(%'", False).split()
check("limits", not own or own[0] == own[1], own)
out = drain("2020-03-10", "2020-03-12", "--set", "max_rows_to_read=300", "--set", "read_overflow_mode=break")
check("a limit that says nothing", "Could not read system.metric_log: it is more than" in out and "nothing" not in out, out)

# When a query may do little, it reads the log in smaller pieces, or says what it left out.
few = drain("2020-03-10", "2020-03-12", "--set", "max_rows_to_read=300")
check("says what is too much", "Could not read system.metric_log: it is more than this user's queries may read" in few and "nothing" not in few and "no query in the log" not in few, few)

if "CREATE USER" in theirs("SHOW GRANTS") or "ALL" in theirs("SHOW GRANTS"):
    theirs(f"CREATE USER {D}_u IDENTIFIED WITH no_password SETTINGS readonly = 1; GRANT SELECT ON {D}.hot TO {D}_u")
    out = drain("2020-03-10", "--user", f"{D}_u")
    check("may see little", f"Could not read system.query_log: this user may not. An admin can allow it with: GRANT SELECT ON system.query_log TO {D}_u" in out and "no query in the log" not in out and "hungry" not in out, out)
    theirs(f"GRANT SELECT ON system.query_log TO {D}_u")
    check("older logs that it may not see", "those of query_log are left out here" in drain("2020-03-10", "--user", f"{D}_u"), out)
    check("nothing is left out", "left out here" not in drain("2020-03-10"))
    theirs(f"GRANT SELECT ON system.* TO {D}_u")
    out = drain("2020-03-10", "--user", f"{D}_u")
    check("readonly is enough", "28% of 2 servers" in out and "heavy-a" in out, out)
    theirs(f"REVOKE SELECT ON system.* FROM {D}_u; GRANT SELECT ON system.query_log_{N} TO {D}_u; GRANT SELECT ON system.query_log TO {D}_u")
    out = drain("2020-03-10", "--user", f"{D}_u")
    check("without the other logs", "CPU     queries 43.8 CPU-hours" in out and "merges and mutations not known" in out and "how much was in use is not known" in out and "heavy-a" in out, out)

# Real ones, if this server logs them.
if theirs("SELECT count() FROM system.tables WHERE database = 'system' AND name = 'query_log'").strip() == "1" and theirs("SELECT value FROM system.settings WHERE name = 'log_queries'").strip() == "1":
    theirs(f"SELECT uniqExact(sipHash128(number)) FROM numbers(3000000); SELECT count() FROM {D}.cold WHERE x = 5; CREATE VIEW {D}.v AS SELECT x FROM {D}.fed; SELECT x FROM {D}.nope;", False)
    # Others may have used this server too, so the lists of the last minutes can be full of their queries. These are
    # copied as they are to a day of their own.
    theirs(f"""SYSTEM FLUSH LOGS; CREATE TABLE system.query_log_{N + 2} AS system.query_log;
        INSERT INTO system.query_log_{N + 2} SELECT * REPLACE (toDate('2019-06-05') AS event_date, toDateTime('2019-06-05 12:00:00', serverTimezone()) AS event_time) FROM (SELECT * FROM system.query_log
        WHERE event_date >= yesterday() AND log_comment = '{D}' AND (query LIKE '%sipHash128(number)) FROM numbers(3%' OR has(tables, '{D}.cold') AND query_kind = 'Select' OR query LIKE 'CREATE VIEW%'));""")
    out = drain("2019-06-05")
    check("real queries", re.search(r"^ .* +1 .* SELECT uniqExact\(sipHash128\(number\)\) FROM numbers\(\?\)", out, re.M), out)
    if line(out, f"  {D}.cold"): check("a real read", re.search(rf"  yes +{D}\.", line(out, f"  {D}.cold")), out)
    if line(out, f"  {D}.fed"): check("a view reads nothing yet", "  not in " in line(out, f"  {D}.fed"), out)
    out = drain("5m")
    check("the last minutes", "queries " in out and "CPU" in out and "The logs have nothing" not in out and "queries nothing" not in out, out)
    if line(out, f"  {D}.cold"): check("a read just now", " ago " in line(out, f"  {D}.cold"), out)
    if line(out, f"  {D}.fed"): check("still none of the view", " ago " not in line(out, f"  {D}.fed"), out)

print(f"{len(failed)} failed: {'; '.join(failed)}" if failed else "all good")
sys.exit(1 if failed else 0)
