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
    r = subprocess.run(["clickhouse", "client", "--port", PORT, "-mn"], input=sql, capture_output=True, text=True, errors="surrogateescape")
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
    diff(["--agent", "x", "diff", "dev", "prod"], code, want + ([f"\n{table}\n", "1 table differs, 8 the same"] if code and table else []))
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
change("CREATE TABLE @.k (a UInt8) ENGINE = Join(ANY, LEFT, a)", "DROP TABLE @.k", [], None, code=1)
# Each pair is different, though it takes a second look. @ is the database.
PAIRS = [
    ("CREATE TABLE @.x (source UInt8, comment UInt8) ENGINE = MergeTree ORDER BY %s", "source", "comment"),
    ("CREATE TABLE @.x (d Date, source UInt8) ENGINE = MergeTree ORDER BY d TTL d + INTERVAL 1 MONTH DELETE WHERE source = %s", "1", "2"),
    ("CREATE TABLE @.x (a Array(UInt8) DEFAULT [1, %s, 3]) ENGINE = MergeTree ORDER BY tuple()", "1", "2"),
    ("CREATE TABLE @.x (a UInt8) ENGINE = MergeTree %s ORDER BY a", "", "PRIMARY KEY tuple()"),
    ("CREATE TABLE @.x (a UInt8, b UInt8) ENGINE = Join(ANY, LEFT, %s)", "a", "b"),
    ("CREATE TABLE @.x (a UInt8) ENGINE = Memory SETTINGS max_rows_to_keep = %s", "100", "200"),
    (f"CREATE VIEW @.x AS SELECT %s.a FROM (SELECT 1 AS a) AS {A} CROSS JOIN (SELECT 2 AS a) AS {B}", A, B),
    ("CREATE TABLE @.x (s String DEFAULT '%s.price') ENGINE = Memory", A, B),
    ("CREATE TABLE @.x (s String DEFAULT '%s') ENGINE = Memory", "\udcf1", "\udcf2"),
    ("CREATE TABLE @.`.inner_x` (s String DEFAULT '%s') ENGINE = Memory", "a", "b"),
    ("CREATE MATERIALIZED VIEW @.x REFRESH EVERY 1 HOUR SETTINGS refresh_retries = 2 (a UInt8) ENGINE = MergeTree ORDER BY a SETTINGS merge_with_ttl_timeout = %s EMPTY AS SELECT 1 AS a", "12", "22"),
    ("CREATE MATERIALIZED VIEW @.x REFRESH EVERY 1 HOUR DEPENDS ON @.%s (a UInt8) ENGINE = MergeTree ORDER BY a EMPTY AS SELECT 1 AS a", "one", "two"),
    ("CREATE DICTIONARY @.x (id UInt64, source UInt64) PRIMARY KEY %s SOURCE(NULL()) LAYOUT(FLAT()) LIFETIME(0)", "id", "source"),
    ("CREATE DICTIONARY @.x (id UInt64, s String) PRIMARY KEY id SOURCE(CLICKHOUSE(TABLE 'rep')) LAYOUT(FLAT()) LIFETIME(0) SETTINGS(max_threads = %s)", "1", "2"),
    ("CREATE TABLE @.x (TTL UInt8, SETTINGS UInt8) ENGINE = MergeTree ORDER BY %s", "TTL", "SETTINGS"),
    ("CREATE TABLE @.x (TTL UInt8) ENGINE = MergeTree %s ORDER BY tuple()", "PARTITION BY TTL", ""),
    (f"CREATE TABLE @.x ({A} Tuple(t Tuple(x UInt8)), {B} Tuple(t Tuple(x UInt8)), y UInt8 DEFAULT %s.t.x) ENGINE = Memory", A, B),
    ("CREATE VIEW @.x AS SELECT * FROM url('http://127.0.0.1:1/?user=a&password=swordfish&n=%s', 'CSV', 'a UInt8')", "1", "2"),
    ("CREATE VIEW @.x AS WITH rep AS (SELECT a FROM @.rep WHERE a > 1) SELECT count() FROM %s", "@.rep", "rep"),
    (f"CREATE VIEW @.x AS SELECT x FROM (SELECT [1] AS `{A}.item`, [2] AS `{B}.item`) ARRAY JOIN %s.item AS x", A, B),
    ("CREATE VIEW @.x AS SELECT replaceRegexpOne('https://user@site', '^https://%s@', '')", ".*", "admin"),
    ("CREATE VIEW @.x AS SELECT * FROM url(concat('http://127.0.0.1:1/', '?password=swordfish&n=%s'), 'CSV', 'a UInt8')", "1", "2"),
    ("CREATE VIEW @.x AS WITH 'swordfish' AS api_key SELECT * FROM url('http://127.0.0.1:1/%s', 'CSV', 'a UInt8', headers('X-API-Key' = api_key))", "1", "2"),
    ("CREATE TABLE @.x (password String DEFAULT 'swordfish%s') ENGINE = Memory", "1", "2"),
    ("CREATE VIEW @.x AS SELECT 'http://me:swordfish@host/%s'", "1", "2"),
    ("CREATE VIEW @.x AS SELECT * FROM url('http://127.0.0.1:1/%s', 'CSV', 'a UInt8', headers('Authorization' = 'swordfish'))", "1", "2"),
    ("CREATE VIEW @.x AS SELECT * FROM url('http://me:swordfish@127.0.0.1:1/%s', 'CSV', 'a UInt8')", "1", "2"),
]
for sql, x, y in PAIRS:
    name = "`.inner_x`" if ".inner_x" in sql else "x"
    kind = "DICTIONARY" if "DICTIONARY" in sql else "TABLE"
    theirs((sql % x).replace("@.", A + "."))
    theirs((sql % x).replace("@.", B + "."))
    diff(["diff", "dev", "prod"], 0, ["10 tables the same"], never=["swordfish"])
    theirs(f"DROP {kind} {B}.{name}")
    theirs((sql % y).replace("@.", B + "."))
    # Newer versions hide an address that is put together, and then diff has to say so.
    r = subprocess.run(["clickhouse", "client", "--port", PORT, "-q", f"SELECT as_select FROM system.tables WHERE database = '{B}' AND name = 'x'"], capture_output=True).stdout
    if b"url(\\'[HIDDEN]\\'" in r:
        diff(["diff", "dev", "prod"], 0, ["10 tables the same\nCompared without what ClickHouse itself hides, such as a password: x\n"], never=["swordfish"])
    else:
        diff(["diff", "dev", "prod"], 1, ["1 table differs, 9 the same"], never=["swordfish"])
    theirs(f"DROP {kind} {A}.{name}; DROP {kind} {B}.{name}")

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

# Settings that cut a list short would make this the same.
if users:
    theirs(f"GRANT SELECT ON {B}.* TO {USER}")
    for x in ("limit = 1", "offset = 1", "read_overflow_mode = 'break', max_rows_to_read = 1", "result_overflow_mode = 'break', max_result_rows = 1", "timeout_overflow_mode = 'break', max_execution_time = 1"):
        theirs(f"ALTER USER {USER} SETTINGS readonly = 1, {x}")
        diff(["diff", "dev", "few"], 2, ["cut a list of tables short"], never=["the same"])
    theirs(f"ALTER USER {USER} SETTINGS readonly = 1, result_overflow_mode = 'break', timeout_overflow_mode = 'break'")
    diff(["diff", "dev", "few", "v*"], 0, ["2 tables the same"])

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
