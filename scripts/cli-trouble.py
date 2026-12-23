#!/usr/bin/env python3
"""Breaks things in a database of its own and checks that `slaughter top --trouble` finds each, says no more
than it should, and is quiet about the rest. Usage: cli-trouble.py [PORT]"""
import atexit, os, subprocess, sys, time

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
    r = subprocess.run(OURS + ["top", "--trouble", "--once", "--filter", filter, *args], capture_output=True, text=True)
    check(f"exit code of {args}", r.returncode == code, r.stderr[:300])
    return r.stdout + r.stderr

theirs(f"CREATE DATABASE {D}")
atexit.register(lambda: theirs(f"DROP DATABASE IF EXISTS {D} SYNC; DROP USER IF EXISTS {D}_u", False))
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

# Someone who may see little is told so. Older servers show such a user an empty table.
if "CREATE USER" in theirs("SHOW GRANTS") or "ALL" in theirs("SHOW GRANTS"):
    theirs(f"CREATE USER {D}_u IDENTIFIED WITH no_password SETTINGS readonly = 1; GRANT SELECT ON {D}.good TO {D}_u", False)
    if theirs(f"SELECT count() FROM system.users WHERE name = '{D}_u'").strip() == "1":
        out = trouble("--user", f"{D}_u")
        check("sees nothing of others", ".stuck" not in out and SECRET not in out, out)
        theirs(f"GRANT SELECT ON system.* TO {D}_u; REVOKE SELECT ON system.merge_tree_settings FROM {D}_u", False)
        out = trouble("--user", f"{D}_u")
        check("names the table that is missing", "not see" not in out or f"GRANT SELECT ON system.merge_tree_settings TO {D}_u" in out, out)

print(f"{failed} failed" if failed else "all good")
sys.exit(1 if failed else 0)
