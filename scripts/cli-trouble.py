#!/usr/bin/env python3
"""Breaks things in a database of its own and checks that `slaughter top --trouble` finds each, says no more
than it should, and is quiet about the rest. Usage: cli-trouble.py [PORT]
The server needs a query_log, part_log, query_views_log and asynchronous_insert_log."""
import atexit, os, socket, subprocess, sys, threading, time

PORT = sys.argv[1] if len(sys.argv) > 1 else "9000"
OURS = [os.path.dirname(os.path.dirname(os.path.abspath(__file__))) + "/bin/slaughter", "--port", PORT]
D = f"trouble_py_{os.getpid()}_{os.urandom(4).hex()}"
SECRET = "swordfish"

failed = 0
def check(name, ok, why=""):
    global failed
    if not ok:
        failed += 1
        print("FAILED", name, why)

def theirs(sql, ok=True):
    r = subprocess.run(["clickhouse", "client", "--port", PORT, "-n"], input=sql, capture_output=True, text=True)
    if ok and r.returncode:
        sys.exit(f"{sql[:300]}\n{r.stderr[:600]}")
    return r.stdout

def trouble(*args, filter=D, code=0):
    ours = [OURS[0]] if "--port" in args else OURS
    r = subprocess.run(ours + ["top", "--trouble", "--once", "--filter", filter, *args], capture_output=True, text=True)
    check(f"exit code of {args}", r.returncode == code, r.stderr[:300])
    return r.stdout + r.stderr

# Creates the logs, which otherwise begin with their first row.
theirs("SYSTEM FLUSH LOGS")
LOGS = theirs("SELECT count() FROM system.tables WHERE database = 'system' AND name IN ('query_log', 'part_log', 'query_views_log', 'asynchronous_insert_log')").strip()
if LOGS != "4":
    sys.exit("this server does not have all four logs")

theirs(f"CREATE DATABASE {D}")
atexit.register(lambda: theirs(f"DROP DATABASE IF EXISTS {D} SYNC; DROP USER IF EXISTS {D}_u, {D}_q; DROP QUOTA IF EXISTS {D}_q", False))
check("nothing is wrong yet", "Nothing like that is wrong" in trouble(), trouble())

theirs(f"""
CREATE TABLE {D}.good (a UInt8) ENGINE = MergeTree ORDER BY tuple();
INSERT INTO {D}.good VALUES (1);
ALTER TABLE {D}.good UPDATE a = 2 WHERE 1 SETTINGS mutations_sync = 0;
CREATE TABLE {D}.stuck (a UInt8, s String) ENGINE = MergeTree ORDER BY tuple();
INSERT INTO {D}.stuck VALUES (1, 'x');
ALTER TABLE {D}.stuck UPDATE a = throwIf(s = 'x', '{SECRET}') WHERE s != '{SECRET}' SETTINGS mutations_sync = 0;
CREATE DICTIONARY {D}.dict (id UInt64, s String) PRIMARY KEY id SOURCE(CLICKHOUSE(QUERY 'SELECT 1 AS id, throwIf(1, \\'{SECRET}\\')::String AS s')) LAYOUT(FLAT()) LIFETIME(0);
CREATE MATERIALIZED VIEW {D}.fresh REFRESH EVERY 1 YEAR (a UInt8) ENGINE = Memory EMPTY AS SELECT throwIf(1, '{SECRET}') AS a;
SYSTEM REFRESH VIEW {D}.fresh;
CREATE TABLE {D}.parts (a UInt8, p UInt8) ENGINE = MergeTree PARTITION BY p ORDER BY a SETTINGS parts_to_delay_insert = 120, parts_to_throw_insert = 160;
CREATE TABLE {D}.some (a UInt8) ENGINE = MergeTree ORDER BY a;
SYSTEM STOP MERGES {D}.parts;
SYSTEM STOP MERGES {D}.some;
""")
theirs(f"SYSTEM RELOAD DICTIONARY {D}.dict", False)
FAST = "SETTINGS max_insert_block_size = 1, min_insert_block_size_rows = 1, min_insert_block_size_bytes = 1, max_threads = 1, max_insert_threads = 1, max_block_size = 1, parts_to_delay_insert = 0"
def pile(table, n): theirs("".join(f"INSERT INTO {D}.{table} VALUES ({i}{', 7' if table == 'parts' else ''});" for i in range(n)))
pile("parts", 110)
pile("some", 110)
WANT = [("✗ mutation", "stuck", "keeps failing with FUNCTION_THROW_IF_VALUE_IS_NON_ZERO, 1 part to go"), ("✗ dictionary", "dict", "does not load: "),
        ("✗ refresh", "fresh", "the last refresh failed with FUNCTION_THROW_IF_VALUE_IS_NON_ZERO"), ("! parts", "parts", "110 parts in partition 7; inserts slow down at 120 and fail at 160")]
for _ in range(60):
    out = trouble()
    if out.count("\n") >= 7: break
    time.sleep(0.5)
lines = out.split("\n")
for what, name, note in WANT:
    check(f"finds {name}", any(l.startswith(what) and f"{D}.{name} " in l and note in l for l in lines), out)
check("counts them", "3 broken   1 to keep an eye on" in lines[0], lines[0])
check("nothing else", len([l for l in lines if l[:2] in ("✗ ", "! ")]) == 4, out)
check("values stay on the server", SECRET not in out)
check("only one", trouble(filter=f"{D}.dict").count("\n") == 4)
check("leaves out", ".dict " not in trouble(filter=f"{D} -dictionary"))
pile("parts", 15)
check("inserts slow down", any(l.startswith("✗ parts") and "125 parts" in l for l in trouble().split("\n")), trouble())

# A table goes by its own limits, and by the size of its parts and all of them together, as inserts do.
OWN = {"low": ("parts_to_delay_insert = 10, parts_to_throw_insert = 12", "12 parts in partition 0; inserts slow down at 10 and fail at 12"), "total": ("max_parts_in_total = 10", "10 parts in all; inserts fail at 10"),
       "large": ("parts_to_delay_insert = 10, parts_to_throw_insert = 12, max_avg_part_size_for_too_many_parts = 1", ""), "small": ("parts_to_delay_insert = 0, parts_to_throw_insert = 12, max_avg_part_size_for_too_many_parts = '1ki'", "12 parts in partition 0; inserts fail at 12"),
       "many": ("max_parts_in_total = '1K'", ""), "inactive": ("inactive_parts_to_delay_insert = 14", "")}
for name, (settings, note) in OWN.items():
    theirs(f"CREATE TABLE {D}.{name} (a UInt8) ENGINE = MergeTree PARTITION BY {'a' if name == 'total' else '0 * a'} ORDER BY a SETTINGS {settings}; SYSTEM STOP MERGES {D}.{name}")
    theirs("".join(f"INSERT INTO {D}.{name} VALUES ({i});" for i in range(12)), False)
# What is broken comes first, however many others there are.
theirs("".join(f"CREATE TABLE {D}.w{i} (a UInt8) ENGINE = MergeTree ORDER BY a SETTINGS parts_to_throw_insert = 26; SYSTEM STOP MERGES {D}.w{i};" + "".join(f"INSERT INTO {D}.w{i} VALUES ({k});" for k in range(14)) for i in range(55)))
lines = [l for l in trouble(filter=f"{D} parts").split("\n") if l[:2] in ("✗ ", "! ")]
for name, (_, note) in OWN.items():
    found = [l for l in lines if f".{name} " in l]
    check(f"parts of {name}", [note in l and l[0] == "✗" for l in found] == ([True] if note else []), found)
check("the worst first", [l[0] for l in lines] == sorted((l[0] for l in lines), key="✗!".index) and len(lines) == 59, len(lines))

# Names that a terminal or a server would obey.
odd = "`a\\'; DROP TABLE x --\x1b[31m\n`"
theirs(f"CREATE TABLE {D}.{odd} (a UInt8, s String) ENGINE = MergeTree ORDER BY tuple(); INSERT INTO {D}.{odd} VALUES (1, 'x'); ALTER TABLE {D}.{odd} UPDATE a = throwIf(s = 'x') WHERE 1 SETTINGS mutations_sync = 0;")
time.sleep(2)
out = trouble(filter=f"{D} mutation drop")
check("odd names", "\x1b" not in out and out.count("\n") == 4 and "✗ mutation" in out, repr(out))
# What it asks itself has limits, and one that is hit is not to look as if all were well.
own = theirs("SYSTEM FLUSH LOGS; SELECT count(), countIf(Settings['readonly'] = '1' AND toFloat64OrZero(Settings['max_execution_time']) BETWEEN 1 AND 60 AND toFloat64OrZero(Settings['max_memory_usage']) BETWEEN 1 AND 1e9) FROM system.query_log WHERE query_id LIKE 'slaughter-top-%' AND event_time > now() - 60 AND type = 'QueryFinish' AND is_initial_query AND user = currentUser() AND query LIKE '%detached_parts%'").split()
check("limits", own[0] == own[1], own)
out = trouble("--set", "max_rows_to_read=1", "--set", "read_overflow_mode=break")
check("a limit that says nothing", "Could not check " in out and "Nothing is wrong." not in out, out)

# Someone who may see little is told so. Older servers show such a user an empty table.
if "CREATE USER" in theirs("SHOW GRANTS") or "ALL" in theirs("SHOW GRANTS"):
    theirs(f"CREATE USER {D}_u IDENTIFIED WITH no_password SETTINGS readonly = 1; GRANT SELECT ON {D}.good TO {D}_u", False)
    if theirs(f"SELECT count() FROM system.users WHERE name = '{D}_u'").strip() == "1":
        out = trouble("--user", f"{D}_u")
        check("sees nothing of others", ".stuck" not in out and SECRET not in out, out)
        theirs(f"GRANT SELECT ON system.* TO {D}_u; REVOKE SELECT ON system.merge_tree_settings FROM {D}_u", False)
        out = trouble("--user", f"{D}_u")
        check("names the table that is missing", "not see" not in out or f"GRANT SELECT ON system.merge_tree_settings TO {D}_u" in out, out)

# What only the logs know. `row` throws for a = 7, so that the same table can do well and badly.
def rows(filter): return [l for l in trouble(filter=f"{D} {filter}").split("\n") if l[:2] in ("✗ ", "! ")]
def insert(table, a, n, settings="async_insert = 0"):
    r = subprocess.run(["clickhouse", "client", "--port", PORT, "-n", "--ignore-error"], input=f"INSERT INTO {D}.{table} SETTINGS {settings} VALUES ({a});\n" * n, capture_output=True, text=True)
    return r.stderr
def table(*names): theirs("".join(f"CREATE TABLE {D}.{n} (a UInt64) ENGINE = MergeTree ORDER BY a;" for n in names))
def view(name, source, target, a="throwIf(a = 7, '" + SECRET + "')::UInt64 + a"): theirs(f"CREATE MATERIALIZED VIEW {D}.{name} TO {D}.{target} AS SELECT {a} AS a FROM {D}.{source}")

# Merges: a column added later has a default that throws, which only a merge works out.
def merging(name, n=12):
    theirs(f"CREATE TABLE {D}.{name} (p UInt8, a UInt64) ENGINE = MergeTree PARTITION BY p ORDER BY a; SYSTEM STOP MERGES {D}.{name};" + "".join(f"INSERT INTO {D}.{name} VALUES ({p}, {i});" for p in (1, 2) for i in range(n))
        + f"ALTER TABLE {D}.{name} ADD COLUMN c UInt8 DEFAULT throwIf(p = 1, '{SECRET}');")
for name in ("m_bad", "m_fixed", "m_dropped", "m_cut"): merging(name)
theirs("".join(f"SYSTEM START MERGES {D}.{name};" for name in ("m_bad", "m_fixed", "m_dropped", "m_cut")))
def failures(name): return int(theirs(f"SYSTEM FLUSH LOGS; SELECT count() FROM system.part_log WHERE database = '{D}' AND table = '{name}' AND event_type = 'MergeParts' AND error NOT IN (0, 236)"))
for name in ("m_bad", "m_fixed", "m_dropped", "m_cut"):
    for _ in range(120):
        if failures(name) >= 4: break
        time.sleep(0.5)
    check(f"{name} fails", failures(name) >= 4)
check("a merge that fails", sorted(l.split()[3] for l in rows("merge")) == sorted(f"{D}.{n}" for n in ("m_bad", "m_fixed", "m_dropped", "m_cut")), rows("merge"))
# One is mended, one goes, and of one the partition does.
theirs(f"ALTER TABLE {D}.m_fixed MODIFY COLUMN c UInt8 DEFAULT 5; DROP TABLE {D}.m_dropped SYNC; ALTER TABLE {D}.m_cut DROP PARTITION 1")
# Cancelled ones are not trouble. A merge has to work out the new column, and that takes it a second, so there is time to stop it.
theirs(f"CREATE TABLE {D}.m_cancelled (a UInt64) ENGINE = MergeTree ORDER BY a; SYSTEM STOP MERGES {D}.m_cancelled; INSERT INTO {D}.m_cancelled SELECT number FROM numbers(50); INSERT INTO {D}.m_cancelled SELECT number FROM numbers(50); ALTER TABLE {D}.m_cancelled ADD COLUMN c UInt8 DEFAULT sleepEachRow(0.01)")
for _ in range(20):
    theirs(f"SYSTEM START MERGES {D}.m_cancelled")
    p = subprocess.Popen(["clickhouse", "client", "--port", PORT, "-q", f"OPTIMIZE TABLE {D}.m_cancelled FINAL SETTINGS optimize_throw_if_noop = 0"], stderr=subprocess.DEVNULL)
    for _ in range(100):
        if p.poll() is not None or int(theirs(f"SELECT count() FROM system.merges WHERE database = '{D}' AND table = 'm_cancelled'")): break
    theirs(f"SYSTEM STOP MERGES {D}.m_cancelled")
    p.wait()
    cancelled = int(theirs(f"SYSTEM FLUSH LOGS; SELECT count() FROM system.part_log WHERE database = '{D}' AND table = 'm_cancelled' AND error = 236"))
    if cancelled >= 3: break
check("merges were cancelled", cancelled >= 3, cancelled)

# What takes too long to break for real goes straight into the log: how many failed, the error, how long each took and how far apart.
MADE = {"m_slow": (2, 241, 400, 1500), "m_twice": (2, 241, 1, 60), "m_routine": (5, 234, 400, 60), "m_locked": (5, 384, 400, 60), "m_long": (50, 241, 60, 72), "m_old": (5, 241, 400, 4000)}
for name, (n, code, secs, apart) in MADE.items():
    theirs(f"""CREATE TABLE {D}.{name} (a UInt64) ENGINE = MergeTree ORDER BY a;
INSERT INTO system.part_log (event_type, event_date, event_time, event_time_microseconds, duration_ms, database, table, table_uuid, part_name, merged_from, error, exception)
SELECT 'MergeParts', toDate(at), at, at, {secs * 1000}, database, name, uuid, 'all_1_9_1', ['all_1_1_0', 'all_2_9_1'], {code}, 'Code: {code}. {SECRET}'
FROM system.tables ARRAY JOIN arrayMap(i -> now() - 5 - i * {apart}, range({1 if name == 'm_old' else 0}, {n})) AS at WHERE database = '{D}' AND name = '{name}'""")
got = [l for l in rows("merge") if any(f".{n} " in l for n in MADE)]
check("made up ones", len(got) == 2 and any(".m_slow " in l and "failed 2 times in the last hour, the last with MEMORY_LIMIT_EXCEEDED, after 13 min of work" in l for l in got) and any(".m_long " in l and " 1h+ " in l for l in got), got)
theirs(f"DROP TABLE {D}.m_slow SYNC; DROP TABLE {D}.m_long SYNC")

# Views: siblings of one that fails get its error in the log, and those that did well since are over.
table("t", "s_bad", "s_twice", "s_fixed", "s_rare", "s_some", "s_chain", "mid", "gone", "s_lost", "`t \\` TO q.z`", "kept")
view("v_good", "s_bad", "t", "a"); view("v_bad", "s_bad", "t"); view("v_twice", "s_twice", "t"); view("v_fixed", "s_fixed", "t"); view("v_rare", "s_rare", "t"); view("v_some", "s_some", "t")
view("v_first", "s_chain", "mid", "a"); view("v_second", "mid", "t"); view("v_quoted", "kept", "`t \\` TO q.z`", "a"); view("v_lost", "s_lost", "gone", "a")
check("nothing wrong with views yet", rows("view") == [], rows("view"))
theirs(f"DROP TABLE {D}.gone SYNC")
for source, n in (("s_bad", 3), ("s_twice", 2), ("s_fixed", 3), ("s_rare", 3), ("s_some", 3), ("s_chain", 3)): check(f"{source} throws", insert(source, 7, n).count("FUNCTION_THROW_IF") >= n)
theirs(f"DROP VIEW {D}.v_fixed; CREATE MATERIALIZED VIEW {D}.v_fixed TO {D}.t AS SELECT a FROM {D}.s_fixed")
insert("s_fixed", 1, 310); insert("s_rare", 1, 310); insert("s_some", 1, 5); insert("kept", 1, 3)

# Async inserts: only those whose client was not told, and not once more for the view that is to blame.
table("a_lost", "a_told", "a_ok", "s_late", "a_both", "a_off", "a_rare", "a_quiet", "a_two", "a_select", "a_again", "a_other", "a_error", "a_double", "a_host")
view("v_late", "s_late", "t")
QUIET, WAITS = "async_insert = 1, wait_for_async_insert = 0", "async_insert = 1, wait_for_async_insert = 1"
check("the client hears nothing", insert("a_lost", f"'{SECRET}'", 3, QUIET) == "")
check("the client is told", insert("a_told", f"'{SECRET}'", 3, WAITS).count("DB::Exception") >= 3)
insert("a_ok", 1, 3, QUIET); insert("s_lost", 7, 3, QUIET)
insert("a_both", f"'{SECRET}'", 1, QUIET); insert("a_both", f"'{SECRET}'", 2, WAITS)
# Those that are not in the query log, whether the client was told or not.
check("told, and not logged", insert("a_off", f"'{SECRET}'", 3, WAITS + ", log_queries = 0").count("DB::Exception") >= 3)
insert("a_rare", f"'{SECRET}'", 3, WAITS + ", log_queries_probability = 0"); insert("a_quiet", f"'{SECRET}'", 3, QUIET + ", log_queries_min_type = 'EXCEPTION_WHILE_PROCESSING'")
insert("a_two", f"'{SECRET}'", 2, WAITS + ", log_queries = 0")
# The same ID for something else later, which says nothing of the insert.
def reuse(name, settings, *then):
    for i in range(3):
        for sql in (f"INSERT INTO {D}.{name} SETTINGS {settings} VALUES ('{SECRET}')", *then):
            subprocess.run(["clickhouse", "client", "--port", PORT, "--query_id", f"{D}_{name}_{i}", "-q", sql], capture_output=True)
UNLOGGED = WAITS + ", log_queries = 0"
reuse("a_select", UNLOGGED, "SELECT 1"); reuse("a_again", UNLOGGED, f"INSERT INTO {D}.a_again SETTINGS {WAITS} VALUES (1)"); reuse("a_other", UNLOGGED, f"INSERT INTO {D}.t VALUES (1)")
reuse("a_error", QUIET, "SELECT throwIf(1)"); reuse("a_double", QUIET); reuse("a_host", UNLOGGED)
# Two inserts that fit, and one that fits but ran elsewhere.
theirs(f"""SYSTEM FLUSH LOGS;
INSERT INTO system.query_log SELECT * REPLACE (query_start_time_microseconds - INTERVAL 1 SECOND AS query_start_time_microseconds) FROM system.query_log WHERE query_id LIKE '{D}_a_double_%' AND type = 'QueryFinish';
INSERT INTO system.query_log (hostname, type, event_date, event_time, event_time_microseconds, query_start_time, query_start_time_microseconds, query_id, query_kind, tables)
SELECT 'elsewhere', 'QueryFinish', event_date, event_time, event_time_microseconds + INTERVAL 1 MILLISECOND, event_time, event_time_microseconds - INTERVAL 1 MILLISECOND, query_id, 'Insert', [concat(database, '.', table)] FROM system.asynchronous_insert_log WHERE query_id LIKE '{D}_a_host_%'""")
# Each on its own, as those that wait together fail together, which is once for the view.
for _ in range(3): insert("s_late", 7, 1, QUIET); time.sleep(1.5)
time.sleep(18)
theirs("SYSTEM FLUSH LOGS")
got = rows("view")
WANT = {"v_bad": "✗ fails on every insert, 3 times", "v_second": "✗ fails on every insert, 3 times", "v_late": "✗ fails on every insert, 3 times", "v_some": "! failed on 3 of 8 inserts", "v_lost": f"✗ its target {D}.gone does not exist"}
for name, note in WANT.items(): check(name, any(f"{D}.{name} " in l and l[0] == note[0] and note[2:] in l for l in got), got)
check("no other view", len(got) == len(WANT), got)
got = rows("async")
UNSURE = "! 3 inserts failed in the last hour, the last with a parsing error; it is not known whether the client was told"
WANT = {"a_lost": "✗ 3 inserts failed in the last hour, the last with a parsing error, and the client was not told", "a_both": "! 1 of 3 inserts failed in the last hour, the last with a parsing error, and the client was not told", "a_off": UNSURE, "a_rare": UNSURE, "a_quiet": UNSURE,
    "a_select": UNSURE, "a_again": UNSURE.replace("! 3", "! 3 of 6"), "a_other": UNSURE, "a_double": UNSURE, "a_host": UNSURE}
WANT["a_error"] = WANT["a_lost"]
for name, note in WANT.items(): check(name, any(f"{D}.{name} " in l and l[0] == note[0] and l.endswith(note[2:]) for l in got), got)
check("no other async insert", len(got) == len(WANT), got)
got = rows("merge")
check("only the merge that still fails", len(got) == 1 and "✗ merge" in got[0] and f"{D}.m_bad " in got[0] and "the last with FUNCTION_THROW_IF_VALUE_IS_NON_ZERO" in got[0], got)
check("a failing mutation is one line", len(rows("stuck")) == 1, rows("stuck"))
check("the logs keep values too", SECRET not in trouble() and SECRET in theirs(f"SELECT exception FROM system.part_log WHERE database = '{D}' AND table = 'm_bad' AND error != 0 LIMIT 1"))

# Who may read the logs, but not see the tables, is told what may be missing.
if theirs(f"SELECT count() FROM system.users WHERE name = '{D}_u'").strip() == "1":
    out = trouble("--user", f"{D}_u", filter=f"{D} merge")
    check("hidden tables", f"{D}.m_bad " in out and "(hidden from this user, or gone by now)" in out and "Some tables may be hidden from this user" in out, out)
    theirs(f"REVOKE SELECT ON system.part_log FROM {D}_u")
    out = trouble("--user", f"{D}_u", filter=f"{D} merge")
    check("a hidden log", ".m_bad " not in out and "part_log" in out and "Nothing like that is wrong in what could be checked." in out, out)
    theirs(f"REVOKE SELECT ON system.query_log FROM {D}_u")
    out = trouble("--user", f"{D}_u", filter=f"{D} async")
    check("a hidden query log", "asynchronous_insert_log (for lack of query_log)" in out and "Nothing like that is wrong in what could be checked." in out, out)
    # Nothing can be asked.
    theirs(f"CREATE USER {D}_q IDENTIFIED WITH no_password; GRANT SELECT ON *.* TO {D}_q; CREATE QUOTA {D}_q FOR INTERVAL 1 YEAR MAX queries = 1 TO {D}_q")
    subprocess.run(["clickhouse", "client", "--port", PORT, "--user", f"{D}_q", "-q", "SELECT 1; SELECT 2"], capture_output=True)
    out = trouble("--user", f"{D}_q")
    check("errors all the way", "Nothing like that is wrong in what could be checked." in out and all(f"{t} (" in " ".join(out.split()) for t in ("the targets of views", "mutations", "part_log", "query_views_log", "asynchronous_insert_log")), out)

# If the server cannot say whether the user sees all tables, that is not a yes. A proxy spoils the question.
def pump(a, b):
    try:
        while data := a.recv(65536): b.sendall(data.replace(b"CHECK GRANT SHOW", b"CHECK GRANX SHOW"))
        b.shutdown(socket.SHUT_WR)
    except OSError: pass
def proxy(door):
    while True:
        a = door.accept()[0]
        b = socket.create_connection(("127.0.0.1", int(PORT)))
        for x, y in ((a, b), (b, a)): threading.Thread(target=pump, args=(x, y), daemon=True).start()
door = socket.create_server(("127.0.0.1", 0))
threading.Thread(target=proxy, args=(door,), daemon=True).start()
check("nothing is hidden", "hidden" not in trouble(filter=f"{D} merge"), trouble(filter=f"{D} merge"))
out = trouble("--port", str(door.getsockname()[1]), filter=f"{D} merge")
check("an error is not a yes", "Some tables may be hidden from this user" in out and any(f"{D}.m_long " in l and "(hidden from this user, or gone by now)" in l for l in out.split("\n")), out)

print(f"{failed} failed" if failed else "all good")
sys.exit(1 if failed else 0)
