#!/usr/bin/env python3
"""Checks `slaughter schema` with bin/slaughter against a server: what it shows of many kinds of tables, to whom, and at what cost.
Usage: cli-schema.py [PORT]. To check users with few rights, it has to be allowed to create one."""
import atexit, os, subprocess, sys

PORT = sys.argv[1] if len(sys.argv) > 1 else "9000"
OURS = [os.path.dirname(os.path.dirname(os.path.abspath(__file__))) + "/bin/slaughter", "--port", PORT]
THEIRS = ["clickhouse", "client", "--port", PORT, "-q"]

def theirs(sql):
    r = subprocess.run(THEIRS + [sql], capture_output=True)
    if r.returncode:
        sys.exit(f"{sql[:200]}\n{r.stderr.decode()[:500]}")
    return r.stdout.decode()

# Names of our own, so that nothing of yours is touched.
D = f"schema_py_{os.getpid()}_{os.urandom(4).hex()}"
FEW, MANY, EMPTY, USER = D, D + "_many", D + "_empty", D + "_user"
users = subprocess.run(THEIRS + [f"CREATE USER {USER} IDENTIFIED WITH no_password SETTINGS readonly = 1"], capture_output=True).returncode == 0
def drop():
    if users:
        theirs(f"DROP USER {USER}; DROP ROW POLICY IF EXISTS {USER} ON {FEW}.hidden; DROP ROW POLICY IF EXISTS {USER}_all ON {FEW}.hidden")
    for d in (FEW, MANY, EMPTY):
        theirs(f"DROP DATABASE IF EXISTS {d}")
atexit.register(drop)

failed = 0
def check(what, want, args=(), code=0, never=()):
    """`want`: what has to be in the output; `never`: what must not."""
    global failed
    r = subprocess.run(OURS + [*args, "schema", *what.split(" ")], capture_output=True, text=True, stdin=subprocess.DEVNULL)
    out = r.stdout + r.stderr
    bad = [w for w in want if w not in out] + [f"not {w}" for w in never if w in out]
    if r.returncode != code or bad:
        failed += 1
        print("FAILED", " ".join(args), what, r.returncode, bad, out[:1500])
    return out

theirs(f"""CREATE DATABASE {FEW}; CREATE DATABASE {MANY}; CREATE DATABASE {EMPTY};
CREATE TABLE {FEW}.visits (user_id UInt64, time DateTime('UTC'), city LowCardinality(String) COMMENT 'by IP', day Date MATERIALIZED toDate(time), low String ALIAS lower(city), seconds Float32 DEFAULT 1, raw String EPHEMERAL,
  INDEX i seconds TYPE minmax GRANULARITY 2, PROJECTION p (SELECT city, count() GROUP BY city)) ENGINE = MergeTree PARTITION BY toYYYYMM(time) PRIMARY KEY user_id ORDER BY (user_id, time) TTL time + INTERVAL 50 YEAR COMMENT 'page views';
CREATE TABLE {FEW}.users (id UInt64, email String, updated DateTime, plan Enum8('free' = 1, 'pro' = 2), n Nullable(UInt8), tags Array(String), t Tuple(a UInt8, b String), m Map(String, String), j JSON, bytes String) ENGINE = ReplacingMergeTree(updated) ORDER BY id;
CREATE TABLE {FEW}.daily (day Date, visits UInt64, users AggregateFunction(uniq, UInt64)) ENGINE = SummingMergeTree ORDER BY day;
CREATE MATERIALIZED VIEW {FEW}.daily_mv TO {FEW}.daily AS SELECT toDate(time) AS day, count() AS visits, uniqState(user_id) AS users FROM {FEW}.visits GROUP BY day;
CREATE MATERIALIZED VIEW {FEW}.own (city String, n UInt64) ENGINE = SummingMergeTree ORDER BY city AS SELECT city, count() AS n FROM {FEW}.visits GROUP BY city;
CREATE VIEW {FEW}.recent AS SELECT user_id FROM {FEW}.visits WHERE user_id = {{id:UInt64}};
CREATE TABLE {FEW}.buffer AS {FEW}.visits ENGINE = Buffer({FEW}, visits, 1, 10, 100, 10, 100, 1000, 10000);
CREATE DICTIONARY {FEW}.names (id UInt64, name String) PRIMARY KEY id SOURCE(CLICKHOUSE(DB '{FEW}' TABLE 'users' PASSWORD 'swordfish')) LAYOUT(FLAT()) LIFETIME(0);
CREATE TABLE {FEW}.`odd name` (`a b` UInt8) ENGINE = MergeTree ORDER BY tuple();
CREATE TABLE {FEW}.wide (id UInt64, {", ".join(f"c{i} UInt8" for i in range(999))}) ENGINE = Memory;
CREATE TABLE {FEW}.hidden (id UInt64, s String) ENGINE = MergeTree ORDER BY id;
CREATE TABLE {FEW}.{FEW} (x UInt8) ENGINE = Memory;
INSERT INTO {FEW}.visits (user_id, time, city) SELECT number, 1700000000 + number, 'Athens' FROM numbers(1000);
INSERT INTO {FEW}.users SELECT number, 'a@b.c', 1700000000, 1, NULL, ['x', 'it\\'s'], (1, 'b'), map('k', 'v'), '{{"a":1}}', if(number = 0, '\\xff\\n\\x1b[31m', repeat('long', 1000)) FROM numbers(10);
INSERT INTO {FEW}.hidden SELECT number, 'x' FROM numbers(20000000);""")
theirs(";".join(f"CREATE TABLE {MANY}.t{i} (a UInt8, b String) ENGINE = {'MergeTree ORDER BY a' if i % 2 else 'Memory'}" for i in range(500)))
theirs(f"INSERT INTO {MANY}.t77 SELECT number, 'x' FROM numbers(1000)")
if users:
    theirs(f"""GRANT SELECT(user_id, city) ON {FEW}.visits TO {USER}; GRANT SELECT ON {FEW}.hidden TO {USER};
CREATE ROW POLICY {USER} ON {FEW}.hidden USING s = 'y' TO {USER}; CREATE ROW POLICY {USER}_all ON {FEW}.hidden USING 1 TO ALL EXCEPT {USER};""")

V = f"{FEW}.visits"
check(V, [f"{V}  MergeTree  1.0K rows, ", "  -- page views\n  sorted by (user_id, time); primary key (user_id); one partition per toYYYYMM(time); TTL time + ", "\n  city LowCardinality(String)", "-- by IP", "day Date MATERIALIZED toDate(time)",
          "low String ALIAS lower(city)", "seconds Float32 DEFAULT 1", "raw String EPHEMERAL\n", "INDEX i seconds TYPE minmax GRANULARITY 2", "PROJECTION p (SELECT", f"{FEW}.daily_mv"], never=["e.g.", "\x1b", "no skip"])
check("visits", [f"{V}  MergeTree"], ["-d", FEW])
check("--examples " + V, ["user_id UInt64", "e.g. 0, 1, 2", "e.g. 'Athens'", "low String ALIAS lower(city)  e.g. 'athens'"])
check(f"--examples {FEW}.users", ["ReplacingMergeTree(updated)", "e.g. 'a@b.c'\n", "plan Enum8('free' = 1, 'pro' = 2)\n", "n Nullable(UInt8)\n", "e.g. ['x','it\\'s']", "e.g. (1,'b')", "e.g. {'k':'v'}", '{"a":', "longlon…"], never=["\x1b"])
check(f"{FEW}.daily_mv", [f"writes to {FEW}.daily\n", "AS SELECT"])
theirs(f"CREATE TABLE {FEW}.auto (a UInt32, `b c` UInt32, INDEX own a TYPE minmax) ENGINE = MergeTree ORDER BY a SETTINGS add_minmax_index_for_numeric_columns = 1")
check(f"{FEW}.auto", ["\n  INDEX own a TYPE minmax", "`b c` TYPE minmax, made by ClickHouse itself"], never=["no skip", "INDEX own a TYPE minmax, made"])
# A table in another database that is written the same.
theirs(f"CREATE TABLE {MANY}.`{FEW}.daily` (z UInt8, INDEX other z TYPE minmax) ENGINE = MergeTree ORDER BY z")
check(f"{FEW}.daily", ["no skip indexes"], ["-d", MANY], never=["INDEX"])
theirs(f"DROP TABLE {FEW}.auto SYNC; DROP TABLE {MANY}.`{FEW}.daily` SYNC")
check(f"{FEW}.daily", ["\n  no skip indexes or projections"])
check(f"{FEW}.daily_mv", ["writes to"], never=["no skip"])
check(f"--examples {FEW}.daily_mv", [f"ask for {FEW}.daily"], code=1)
check(f"--examples {FEW}.own", ["MaterializedView of SummingMergeTree  1 row", "sorted by (city)", "e.g. 1000"])
check(f"{FEW}.recent", ["(id = UInt64)", "AS SELECT user_id"])
check(f"--examples {FEW}.recent", ["is a view"], code=1)
check(f"{FEW}.buffer", ["Buffer", f"writes them to {V}"])
check(f"{FEW}.names", ["keyed by id", f"dictGet('{FEW}.names', 'name', id)"], never=["swordfish"])
check(f"{FEW}.odd name", [f"{FEW}.`odd name`  MergeTree  empty", "no sort key", "`a b` UInt8"])
out = check(FEW, [f"and {1000 - 100} more columns: slaughter schema {FEW}.wide", f"{FEW}.hidden", f"{FEW}.recent"], never=[".inner", "INDEX", "AS SELECT"])
if len(check(f"{FEW}.wide", ["c998 UInt8"]).split("\n")) != 1004: failed += 1; print("FAILED wide")
check(FEW, [f"{FEW}.{FEW}  Memory", f"There is also a database {FEW}: slaughter schema '{FEW}.*'"], ["-d", FEW])
check(f"{FEW}.dai*", [f"{FEW}.daily  ", f"{FEW}.daily_mv  "], never=["visits  MergeTree"])
out = check(MANY, [f"{MANY}: 500 tables, biggest first\nt77  MergeTree  1.0K rows, ", "  sorted by (a)  2 columns\n", "Smaller: ", f"{MANY}.TABLE"])
if len(out) > 20000: failed += 1; print("FAILED: long", len(out))
check("", [f"The database {EMPTY} has no tables", "Other databases: ", FEW], ["-d", EMPTY])
check(EMPTY, [f"The database {EMPTY} has no tables"])
check(f"{FEW}.vists", [f"Did you mean {V}"], code=1)
check(f"--examples {FEW}.vists", [f"Did you mean {V}"], code=1)
check("vists", ["there is no table or database vists", V], code=1)
check(f"{FEW}.zz*", ["no table"], code=1)
check(f"{FEW}.x'y", ["there is no table"], code=1)
check(f"--examples {FEW}", ["one table"], code=1)
# Few rights, and no settings.
if users:
    check(f"--examples {V}", ["user_id UInt64", "city LowCardinality(String)", "e.g. 'Athens'"], ["-u", USER], never=["day Date", "raw String"])
    check(FEW, [f"{V}  "], ["-u", USER], never=[f"{FEW}.users"])
    check(f"{FEW}.users", ["there is no table"], ["-u", USER], code=1)
    check(f"--examples {FEW}.hidden", ["sorted by (id)", "no examples"], ["-u", USER], code=1)
else:
    print("not checked: users with few rights, as this server lets nobody create one")
# The examples of a large table come from a few rows.
check(f"--examples {FEW}.hidden", ["20.0M rows", "e.g. 0, 1, 2"])
theirs("SYSTEM FLUSH LOGS")
# Not every server keeps a log of queries.
if theirs("EXISTS system.query_log") == "1\n":
    read = theirs(f"SELECT max(read_rows) FROM system.query_log WHERE type = 'QueryFinish' AND user != '{USER}' AND query LIKE '%AS row FROM `{FEW}`.`hidden`%' AND query NOT LIKE '%query_log%'")
    if not 0 < int(read) < 100000: failed += 1; print("FAILED: examples read", read)

print("all good" if not failed else f"{failed} failed")
sys.exit(failed > 0)
