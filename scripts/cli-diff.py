#!/usr/bin/env python3
"""Checks `slaughter diff` with bin/slaughter: two databases of one server that begin the same, then one change after the other.
Usage: cli-diff.py [PORT]. To check users with few rights, the server has to let us create one."""
import atexit, os, subprocess, sys, tempfile

PORT = sys.argv[1] if len(sys.argv) > 1 else "9000"
SLAUGHTER = os.path.dirname(os.path.dirname(os.path.abspath(__file__))) + "/bin/slaughter"
# Names of our own, so that nothing of yours is touched.
ME = f"diff_py_{os.getpid()}_{os.urandom(4).hex()}"
A, B, MANY, USER = ME + "_a", ME + "_b", ME + "_many", ME + "_user"

def theirs(sql, ok=False):
    r = subprocess.run(["clickhouse", "client", "--port", PORT, "-mn"], input=sql, capture_output=True, text=True)
    if r.returncode and not ok:
        sys.exit(f"{sql[:300]}\n{r.stderr[:500]}")
    return r.returncode == 0

users = theirs(f"CREATE USER {USER} IDENTIFIED WITH no_password SETTINGS readonly = 1", ok=True)
def drop():
    for d in (A, B, MANY):
        theirs(f"DROP DATABASE IF EXISTS {d}")
    if users:
        theirs(f"DROP USER {USER}")
atexit.register(drop)

folder = tempfile.TemporaryDirectory()
FILE = folder.name + "/connections.toml"
with open(FILE, "w") as f:
    for name, port, user, db, more in (("dev", PORT, "default", A, ""), ("prod", PORT, "default", B, 'read_only = true\nmax_time = "30s"'), ("few", PORT, USER, B, ""), ("many", PORT, "default", MANY, ""), ("gone", 1, "default", A, "")):
        f.write(f'[{name}]\nurl = "clickhouse://{user}@localhost:{port}/{db}"\n{more}\n')
os.chmod(FILE, 0o600)

failed = 0
def diff(args, code, want=(), never=()):
    global failed
    r = subprocess.run([SLAUGHTER, *args], capture_output=True, text=True, stdin=subprocess.DEVNULL, env={**os.environ, "SLAUGHTER_CONNECTIONS": FILE})
    out = r.stdout + r.stderr
    bad = [w for w in want if w not in out] + [f"not {w}" for w in never if w in out]
    if r.returncode != code or bad:
        failed += 1
        print("FAILED", args, r.returncode, bad, out[:2000])
    return r.stdout

def make(d, only=None):
    return [f"CREATE DATABASE {d}",
f"""CREATE TABLE {d}.visits (user_id UInt64 CODEC(Delta, ZSTD), time DateTime('UTC'), city LowCardinality(String) DEFAULT 'x' COMMENT 'by IP' TTL time + INTERVAL 1 DAY, day Date MATERIALIZED toDate(time), low String ALIAS lower(city),
  f Float64 DEFAULT if(user_id > 3 AND (city = 'a' OR NOT (city IN ('b','c'))), -1, 2.5e3), raw String EPHEMERAL, g Float64 DEFAULT user_id / 2, e Enum8('b' = 2, 'a' = 1), INDEX i f TYPE minmax GRANULARITY 2, INDEX tx city TYPE bloom_filter GRANULARITY 1,
  CONSTRAINT pos CHECK user_id >= 0, PROJECTION p (SELECT city, count() GROUP BY city)) ENGINE = MergeTree PARTITION BY toYYYYMM(time) PRIMARY KEY user_id ORDER BY (user_id, time) TTL time + INTERVAL 50 YEAR SETTINGS ttl_only_drop_parts = 1""",
f"CREATE TABLE {d}.daily (day Date, n UInt64, u AggregateFunction(uniq, UInt64)) ENGINE = SummingMergeTree((n)) ORDER BY day",
f"CREATE TABLE {d}.rep (a UInt8, v UInt32) ENGINE = ReplacingMergeTree(v) ORDER BY a",
f"CREATE MATERIALIZED VIEW {d}.daily_mv TO {d}.daily AS SELECT toDate(time) AS day, count() AS n, uniqState(user_id) AS u FROM {d}.visits WHERE (city, user_id) IN (('a', 1), ('b', 2)) GROUP BY day",
f"CREATE MATERIALIZED VIEW {d}.own (city String, n UInt64) ENGINE = SummingMergeTree ORDER BY city AS SELECT city, count() AS n FROM {d}.visits GROUP BY city",
f"CREATE DICTIONARY {d}.names (id UInt64, name String DEFAULT 'n') PRIMARY KEY id SOURCE(CLICKHOUSE(DB '{d}' TABLE 'rep' PASSWORD 'swordfish')) LAYOUT(HASHED()) LIFETIME(MIN 5 MAX 10)",
f"CREATE VIEW {d}.v AS SELECT v.user_id, r.a, dictGet('{d}.names', 'name', v.user_id) AS name FROM {d}.visits AS v LEFT JOIN (SELECT * FROM {d}.rep FINAL) AS r ON v.user_id = r.a WHERE v.user_id = {{id:UInt64}}",
f"CREATE TABLE {d}.`odd name` (`a b` UInt8) ENGINE = Memory",
f"CREATE TABLE {d}.buffer AS {d}.rep ENGINE = Buffer({d}, rep, 1, 10, 100, 10, 100, 1000, 10000)"]

for d in (A, B):
    for sql in make(d):
        theirs(sql)

# Two databases with different names, one of them with rows in it.
theirs(f"INSERT INTO {B}.visits (user_id, time) SELECT number, now() FROM numbers(1000)")
diff(["diff", "dev", "prod"], 0, [f"dev is {A} on localhost:{PORT}, prod is {B} on ", "\n9 tables the same\n"], never=["swordfish"])
diff(["diff", "dev", "prod", "visits"], 0, ["1 table the same"])
diff(["diff", "dev", "prod", "da*"], 0, ["2 tables the same"])
diff(["diff", "dev", "prod", f"{A}.*"], 0, [f"prod is {A}", "9 tables the same"])
diff(["-d", A, "diff", "dev", "prod"], 0, [f"prod is {A}"])

def change(sql, back, want, table="visits", code=1):
    """Makes one change in prod's database, looks, and undoes it."""
    theirs(sql.replace("@", B))
    diff(["--agent", "x", "diff", "dev", "prod"], code, want + ([f"\n{table}\n", "1 table differs, 8 the same"] if code else []))
    theirs(back.replace("@", B))
    diff(["diff", "dev", "prod"], 0)

V = "ALTER TABLE @.visits "
change(V + "ADD COLUMN x String DEFAULT 'q' AFTER city", V + "DROP COLUMN x", ["\n  only in prod: column x String DEFAULT 'q'\n"])
change(V + "MODIFY COLUMN g Float32", V + "MODIFY COLUMN g Float64", ["\n  column g\n    dev   Float64 DEFAULT user_id / 2\n    prod  Float32 DEFAULT user_id / 2\n"])
change(V + "MODIFY COLUMN time CODEC(DoubleDelta)", V + "MODIFY COLUMN time REMOVE CODEC", ["\n    prod  DateTime('UTC') CODEC(DoubleDelta)\n"])
change(V + "MODIFY COLUMN city REMOVE TTL", V + "MODIFY COLUMN city LowCardinality(String) TTL time + INTERVAL 1 DAY", ["DEFAULT 'x' TTL time + toIntervalDay(1)\n    prod  LowCardinality(String) DEFAULT 'x'\n"])
change(V + "MODIFY TTL time + INTERVAL 60 YEAR", V + "MODIFY TTL time + INTERVAL 50 YEAR", ["\n  TTL\n    dev   time + toIntervalYear(50)\n    prod  time + toIntervalYear(60)\n"])
change(V + "DROP INDEX tx", V + "ADD INDEX tx city TYPE bloom_filter GRANULARITY 1", ["\n  only in dev: INDEX tx city TYPE bloom_filter GRANULARITY 1\n"])
change(V + "DROP CONSTRAINT pos", V + "ADD CONSTRAINT pos CHECK user_id >= 0", ["\n  only in dev: CONSTRAINT pos CHECK user_id >= 0\n"])
change(V + "DROP PROJECTION p", V + "ADD PROJECTION p (SELECT city, count() GROUP BY city)", ["\n  only in dev: PROJECTION p (SELECT city, count() GROUP BY city)\n"])
change(V + "MODIFY SETTING merge_with_ttl_timeout = 99", V + "RESET SETTING merge_with_ttl_timeout", ["\n  only in prod: setting merge_with_ttl_timeout = 99\n"])
change(V + "MODIFY COLUMN e Enum8('b' = 2, 'a' = 1) FIRST", V + "MODIFY COLUMN e Enum8('b' = 2, 'a' = 1) AFTER g", ["\n  order of columns\n    dev   user_id, ", "\n    prod  e, user_id, "])
change(V + "COMMENT COLUMN city 'else', MODIFY COMMENT 'page views'", V + "COMMENT COLUMN city 'by IP'", [], code=0)
change("DROP TABLE @.`odd name`; CREATE TABLE @.`odd name` (`a b` UInt8) ENGINE = MergeTree ORDER BY `a b`", "DROP TABLE @.`odd name`; CREATE TABLE @.`odd name` (`a b` UInt8) ENGINE = Memory",
       ["\n  engine\n    dev   Memory\n    prod  MergeTree\n  sorted by\n    dev   none\n    prod  `a b`\n"], "`odd name`")
MV = make(B)[4]
change("DROP TABLE @.daily_mv; " + MV.replace("('b', 2)", "('b', 3)"), "DROP TABLE @.daily_mv; " + MV, ["\n  query\n", "('b', 3)"], "daily_mv")

# Tables on one side only, and what this user may not see.
theirs(f"DROP TABLE {B}.`odd name`; CREATE TABLE {B}.new (a UInt8) ENGINE = Memory")
diff(["diff", "dev", "prod"], 1, ["Only in dev: `odd name`\n", "Only in prod: new\n", "\n2 only on one side, 8 the same\n"])
diff(["diff", "dev", "prod", "new"], 1, ["Only in prod: new\n"])
if users:
    theirs(f"GRANT SHOW TABLES ON {B}.visits TO {USER}")
    # Only newer versions keep the statement from a user like this.
    seen = subprocess.run(["clickhouse", "client", "--port", PORT, "-u", USER, "-q", f"SELECT create_table_query != '' FROM system.tables WHERE database = '{B}' AND name = 'visits'"], capture_output=True, text=True).stdout
    if seen == "0\n":
        diff(["diff", "dev", "few", "visits"], 2, ["slaughter: not compared, as the user of few may not read all their columns: visits"], never=["the same"])
        diff(["diff", "dev", "few"], 2, ["Only in dev: buffer, daily, ", "not compared"], never=["rep, v, visits"])
    else:
        diff(["diff", "dev", "few", "visits"], 0, ["1 table the same"])
        diff(["diff", "dev", "few"], 1, ["Only in dev: buffer, daily, "], never=["rep, v, visits"])
    theirs(f"GRANT SELECT ON {B}.visits TO {USER}; GRANT SELECT ON {B}.v TO {USER}")
    diff(["diff", "dev", "few", "v*"], 0, ["2 tables the same"])
else:
    print("not checked: users with few rights, as this server lets nobody create one")

# Trouble is 2, so that a script can tell it from a difference.
diff(["diff", "dev", "prod", "nope"], 2, ["neither user can see nope"])
diff(["diff", "dev", "prod", "*.visits"], 2, ["one database at a time"])
diff(["diff", "dev"], 2, ["two saved connections"])
diff(["diff"], 2, ["two saved connections"])
diff(["diff", "dev", "dev"], 2, ["two saved connections"])
diff(["diff", "dev", "stage"], 2, ["there is no connection stage"])
diff(["diff", "dev", "gone"], 2, ["slaughter: gone: "])
diff(["--host", "localhost", "diff", "dev", "prod"], 2, ["--host names another"])
diff(["dev", "diff", "prod"], 1, ["the word diff comes first"])

# Many tables stay readable.
theirs(f"CREATE DATABASE {MANY}")
cols = ", ".join(f"c{i} UInt8" for i in range(100))
theirs(";".join(f"CREATE TABLE {MANY}.t{i} ({cols}) ENGINE = Memory" for i in range(300)))
theirs(f"CREATE DATABASE {ME}_x; " + ";".join(f"CREATE TABLE {ME}_x.t{i} ({cols.replace('UInt8', 'Int8')}) ENGINE = Memory" for i in range(300)))
try:
    out = diff(["-d", f"{ME}_x", "diff", "dev", "prod"], 0)
    with open(FILE, "a") as f:
        f.write(f'[other]\nurl = "clickhouse://default@localhost:{PORT}/{ME}_x"\n')
    out = diff(["diff", "many", "other"], 1, ["  and 70 more differences: slaughter diff many other t0\n", "\nDifferent too: ", "\n300 tables differ\n"])
    if len(out) > 40000: failed += 1; print("FAILED: long", len(out))
    out = diff(["diff", "many", "other", "t0"], 1, ["column c99\n"])
finally:
    theirs(f"DROP DATABASE {ME}_x")

print("all good" if not failed else f"{failed} failed")
sys.exit(failed > 0)
