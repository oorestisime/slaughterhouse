#!/usr/bin/env python3
"""Inserts random rows of many types with bin/slaughter, as TSV, CSV and JSON, and checks that ClickHouse holds what was sent.
Then checks what gets refused, and given the HTTP port, Parquet and the like. Usage: cli-inserts.py [PORT] [ROUNDS] [HTTP_PORT]"""
import atexit, json, os, subprocess, sys

PORT = sys.argv[1] if len(sys.argv) > 1 else "9000"
ROUNDS = int(sys.argv[2]) if len(sys.argv) > 2 else 5
OURS = [os.path.dirname(os.path.dirname(os.path.abspath(__file__))) + "/bin/slaughter", "--port", PORT]
THEIRS = ["clickhouse", "client", "--port", PORT, "--allow_suspicious_low_cardinality_types", "1", "--output_format_csv_serialize_tuple_into_separate_columns", "0", "--enable_time_time64_type", "1", "-q"]
# No floats inside arrays: ClickHouse itself reads those one step off now and then.
TYPES = """UInt8|Int8|UInt16|Int32|UInt64|Int64|UInt128|Int256|Float32|Float64|Decimal(9, 3)|Decimal(38, 10)|Bool|Date|Date32|DateTime
DateTime('Asia/Kolkata')|DateTime64(3)|DateTime64(6, 'UTC')|String|FixedString(5)|UUID|IPv4|IPv6|Enum8('a' = -1, 'it\\'s' = 2)|Enum16('x, y' = 300)
Nullable(Int32)|Nullable(String)|Nullable(Date)|LowCardinality(String)|LowCardinality(Nullable(String))|Array(UInt32)|Array(Nullable(String))
Array(Array(Int8))|Tuple(Int32, String)|Tuple(a Int32, `b c` Nullable(String))|Map(String, UInt64)|Map(UInt8, Array(String))|Array(Map(String, Decimal(20, 3)))|DateTime64(0)
Tuple(m Map(String, String), n Array(Tuple(UInt8, String)))|Nullable(Decimal(18, 4))|Array(Date)|Array(UUID)|Array(Bool)""".replace("\n", "|").split("|")

def run(cmd, data=b""):
    return subprocess.run(cmd, input=data, capture_output=True)

def theirs(sql):
    r = run(THEIRS + [sql])
    if r.returncode:
        sys.exit(f"{sql[:200]}\n{r.stderr.decode()[:500]}")
    return r.stdout

# Names of our own, so that nothing of yours is touched.
A, B, C = (f"inserts_py_{os.getpid()}_{os.urandom(4).hex()}_{x}" for x in "abc")
made = []
def create(name, columns):
    theirs(f"CREATE TABLE {name} ({columns}) ENGINE = Memory")
    made.append(name)

def drop():
    for name in made:
        run(THEIRS + [f"DROP TABLE {name}"])
atexit.register(drop)

failed = 0
def check(name, ok, why=""):
    global failed
    if not ok:
        failed += 1
        print("FAILED", name, why)

columns = ", ".join(f"c{i} {t}" for i, t in enumerate(TYPES))
create(A, columns)
create(B, columns)
for seed in range(ROUNDS):
    theirs(f"TRUNCATE TABLE {A}")
    theirs(f"INSERT INTO {A} SELECT * FROM generateRandom('{columns.replace(chr(92), chr(92) * 2).replace(chr(39), chr(92) + chr(39))}', {seed}, 12, 4) LIMIT 500")
    for f in ("TSV", "TSVWithNames", "CSV", "CSVWithNames", "JSONEachRow", "Values"):
        # JSON holds only UTF-8, and has no word for nan. The rest carries any bytes.
        cols = ", ".join(f"c{i}" for i, t in enumerate(TYPES) if f in ("TSV", "CSV", "TSVWithNames", "CSVWithNames") or not ("String" in t or "Float" in t))
        theirs(f"TRUNCATE TABLE {B}")
        r = run(OURS + [f"INSERT INTO {B} ({cols}) {'VALUES' if f == 'Values' else 'FORMAT ' + f}"], theirs(f"SELECT {cols} FROM {A} FORMAT {f}"))
        check(f"seed {seed} as {f}", r.returncode == 0, r.stderr.decode()[:300])
        a, b = (theirs(f"SELECT {cols} FROM {t} FORMAT TSV").split(b"\n") for t in (A, B))
        for x, y in zip(a, b):
            if x != y:
                x, y = x.split(b"\t"), y.split(b"\t")
                k = next(k for k, (p, q) in enumerate(zip(x, y)) if p != q)
                check(f"seed {seed} as {f}", False, f"{cols.split(', ')[k]}: sent {x[k][:80]}, stored {y[k][:80]}")
                break
        check(f"seed {seed} as {f}", len(a) == len(b), f"{len(a)} rows sent, {len(b)} stored")

norm = lambda x: json.dumps(json.loads(x))

def cases(columns, good, bad):
    """`good`: statement, input, what the table then holds as JSON. `bad`: what must fail and insert nothing."""
    name = f"{C}{len(made)}"
    create(name, columns)
    for sql, data, want in good:
        theirs(f"TRUNCATE TABLE {name}")
        r = run(OURS + [sql.replace("$", f"INSERT INTO {name}")], data.encode())
        got = theirs(f"SELECT * FROM {name} FORMAT JSONCompactEachRow").decode().split("\n")[:-1]
        check(f"{sql} <- {data!r}", r.returncode == 0 and sorted(map(norm, got)) == sorted(map(norm, want)), f"{got} {r.stderr.decode()}")
    theirs(f"TRUNCATE TABLE {name}")
    for sql, data in bad:
        r = run(OURS + [sql.replace("$", f"INSERT INTO {name}")], data.encode())
        n = theirs(f"SELECT count() FROM {name}")
        check(f"refusing {sql} <- {data!r}", r.returncode == 1 and n == b"0\n", f"{n} {r.stderr.decode()}")

Z = ',"2020-01-01 00:00:00"]'
cases("a UInt8 DEFAULT 7, b String DEFAULT 'x', c DateTime('UTC') DEFAULT '2020-01-01 00:00:00'", [
    ("$", "b,a\nhdr,1\n\"q\"\"u,o\",2\n", ['[1,"hdr"' + Z, '[2,"q\\"u,o"' + Z]),
    ("$ FORMAT CSV", '4,z,1700000000\r\n5,"",\r\n,,\r\n\r\n', ['[4,"z","2023-11-14 22:13:20"]', '[5,""' + Z, '[7,"x"' + Z]),
    ("$", "a\tb\n6\tp\\tq\n", ['[6,"p\\tq"' + Z]),
    ("$", "a\tb", []),
    ("$ (a, b)", "6\t\\x61\\q\\\\\\'", ['[6,"a\\\\q\\\\\'"' + Z]),
    ("$", '[{"a":8},\n{"a":10,"b":5}]', ['[8,"x"' + Z, '[10,"5"' + Z]),
    ("$", '{"a":true,"b":"\\u00e9\\n","c":"2026-07-01T10:00:00+02:00","zz":[1]}', ['[1,"é\\n","2026-07-01 08:00:00"]']),
    ('$ FORMAT JSONEachRow {"a":7,"b":"in;line"} {"a":9}', "", ['[7,"in;line"' + Z, '[9,"x"' + Z]),
    ("$ (a, b) VALUES (1 + 1, upper('q')), (3, 'it''s; ok'), (DEFAULT, NULL), /* , */ (1.0, concat('a', ')')), (1, '\\x41\\n') // end", "",
     ['[2,"Q"' + Z, '[3,"it\'s; ok"' + Z, '[7,"x"' + Z, '[1,"a)"' + Z, '[1,"A\\n"' + Z]),
    ("$ (a, c) VALUES (1, toDateTime('2026-01-01 00:00:00', 'Asia/Tokyo')), (2, 1700000000)", "", ['[1,"x","2025-12-31 15:00:00"]', '[2,"x","2023-11-14 22:13:20"]']),
    ("$", "", []),
], [("$", d) for d in ("1.5,x,\n", "300,x,\n", "-1,x,\n", "bad,x,\n", "1,x,2026-13-01\n", "1,x,2110-01-01\n", "1,x,1960-01-01\n", "1,2\n", '{"a":1', "[1,2]", '{"a":1}\nnope', '"1,x,\n')]
  + [(f"$ (a) VALUES {v}", "") for v in ("(300)", "(-1)", "(1.5)", "(200 + 100)", "(1), (2, 3)", "(1", "(1,)", "()", "1", "('')", "(nope)", "(1) SELECT 1")])

cases("s String DEFAULT 'd'", [
    ("$ FORMAT CSV", 'one\n\ntwo\n"\\N"\n\\N\n""\n', ['["one"]', '["d"]', '["two"]', '["\\\\N"]', '["d"]', '[""]']),
    ("$ FORMAT TSV", "one\n\ntwo\n", ['["one"]', '[""]', '["two"]']),
    ("$ FORMAT TSV", "s\nq", ['["q"]']),
], [])

W = "n Nullable(UInt8) DEFAULT 17, r Array(UInt8) DEFAULT [8], m Map(String, UInt8), d Array(Nullable(Date)), t Tuple(x Int8, y Array(Map(UInt8, Int64))), k Nullable(UInt16) DEFAULT n + 1"
cases(W, [
    ("$", "{}", ['[17,[8],{},[],[0,[]],18]'.replace("[0,[]]", '{"x":0,"y":[]}')]),
    ("$", '{"n":null,"r":null,"m":{"a":255},"d":["2026-02-03",null],"t":{"y":[{"1":"-5"}]},"k":3}', ['[null,[8],{"a":255},["2026-02-03",null],{"x":0,"y":[{"1":-5}]},3]']),
    ("$ (n, r) FORMAT CSV", '1,"[1,2]"\n,\n\\N,[]\n', ['[1,[1,2],{},[],{"x":0,"y":[]},2]', '[17,[8],{},[],{"x":0,"y":[]},18]', '[null,[],{},[],{"x":0,"y":[]},null]']),
    ("$ (n, r, m, d) VALUES (1, [1, 2], {'a': 1}, ['2026-01-01', NULL]), (DEFAULT, DEFAULT, map('b', 1 + 1), [toDate('2026-01-02')]), (NULL, range(3), {}, [])", "",
     ['[1,[1,2],{"a":1},["2026-01-01",null],{"x":0,"y":[]},2]', '[17,[8],{"b":2},["2026-01-02"],{"x":0,"y":[]},18]', '[null,[0,1,2],{},[],{"x":0,"y":[]},null]']),
], [("$", d) for d in ('{"r":[256]}', '{"r":[-1]}', '{"r":[1.5]}', '{"m":{"a":300}}', '{"d":["2026-13-01"]}', '{"d":["2200-01-01"]}', '{"t":{"x":200}}', '{"r":["1,2"]}', '{"k":70000}')]
  + [(f"$ (r) VALUES {v}", "") for v in ("([256])", "([200 + 100])", "([-1])", "(range(300))")] + [("$ (r) FORMAT CSV", '"[256]"'), ("$ (m) FORMAT TSV", "{'a':256}")])

cases("a DateTime64(3, 'UTC'), b Date32", [("$ VALUES ('1900-01-01', '2299-12-31')", "", ['["1900-01-01 00:00:00.000","2299-12-31"]'])],
      [("$", d) for d in ("2400-01-01,2020-01-01\n", "2020-01-01,1800-01-01\n")])

# Defaults that use other columns, and a column named like our own.
cases("a UInt8 DEFAULT 7, b Nullable(UInt8) DEFAULT a + 1, _in_0 String, r Array(UInt8) DEFAULT [b, c], c UInt8 DEFAULT 3, e String MATERIALIZED 'm'", [
    ("$", "{}", ['[7,8,"",[8,3],3]']),
    ("$ (a, _in_0, r)", '{"a":1,"_in_0":"z"}', ['[1,2,"z",[2,3],3]']),
    ("$ (a, _in_0, r) VALUES (1, 'q', [])", "", ['[1,2,"q",[],3]']),
], [])
cases("a Nullable(UInt8) DEFAULT 17", [("$", "{}", ["[17]"]), ("$ VALUES (DEFAULT), (NULL)", "", ["[17]", "[null]"]), ("$ FORMAT CSV", "\n", ["[17]"])], [])
cases("a UInt8, b UInt8 DEFAULT a + 1", [("$", '{"a":4}', ["[4,5]"])], [])

# Blanks around CSV fields, quotes, empty fields and nulls.
cases("s String DEFAULT 'x', n LowCardinality(Nullable(String)) DEFAULT 'd', a UInt32 DEFAULT 42", [
    ("$ (s, n)", 'Alice, "Boston, MA"\nBob, \\N\n \t"q""\nz" , "\\N"\r\n a b ,\n', ['["Alice","Boston, MA",42]', '["Bob",null,42]', '["q\\"\\nz","\\\\N",42]', '["a b","d",42]']),
    ("$ (n, a) VALUES (DEFAULT, DEFAULT), (NULL, NULL), ('ok', 1)", "", ['["x","d",42]', '["x",null,42]', '["x","ok",1]']),
    ("$ (n, a) FORMAT CSV", '"",""\n,\n', ['["x","",0]', '["x","d",42]']),
    ("$ (n, a) FORMAT TSV", "\t\n\\N\t\\N\n", ['["x","",0]', '["x",null,42]']),
    ("$ (n, a)", '{"n":"","a":""}{"n":null,"a":null}{}', ['["x","",0]', '["x",null,42]', '["x","d",42]']),
    ("$ (a, s) SETTINGS input_format_csv_detect_header = 0 FORMAT CSV", "1,s\n", ['["s","d",1]']),
    ("$ (s, a) SETTINGS input_format_csv_detect_header = 0 FORMAT CSV", "s,1\n", ['["s","d",1]']),
    ("$ (s, a) SETTINGS format_csv_delimiter = ';' FORMAT CSV", "1,5;2\n", ['["1,5","d",2]']),
], [("$ (s, a)", x) for x in ('"x"z,1\n', '"x,1\n', "a,b,3\n")] + [("$ (a) SETTINGS input_format_null_as_default = 0 VALUES (NULL)", ""), ("$ (a) SETTINGS input_format_null_as_default = 0 FORMAT CSV", "\\N\n"), ("$ (a) SETTINGS input_format_allow_errors_num = 5 FORMAT CSV", "1\n"), ("$", '{"a":1,"a":2}')])
cases("n String", [("$ FORMAT CSV", "\nn\nx\n", ['[""]', '["n"]', '["x"]']), ("$ FORMAT CSV", "n\n\nx\n", ['[""]', '["x"]'])], [])
cases("d DateTime('UTC') DEFAULT now(), t Tuple(UInt8, String)", [], [("$ (d) FORMAT CSV", '""\n'), ("$ (d)", '{"d":""}'), ("$", '{"t":{"a":1}}')])
cases("total Decimal(10, 2) DEFAULT price * 10, price Decimal(10, 2) DEFAULT 1.239", [("$ (total) VALUES (DEFAULT)", "", ["[12.3,1.23]"])], [])
cases("r Array(LowCardinality(Nullable(String))), a DateTime64(9, 'UTC'), b DateTime64(3, 'UTC')", [
    ("$", '{"r":["a",null],"a":1700000000123456789,"b":946684800000}', ['[["a",null],"2023-11-14 22:13:20.123456789","2000-01-01 00:00:00.000"]']),
    ("$ (a, b) FORMAT CSV", "1700000000123456789,946684800000\n", ['[[],"2023-11-14 22:13:20.123456789","2000-01-01 00:00:00.000"]']),
], [("$", '{"b":1700000000.0}')])

cases("a String, b String", [
    ("$", '"one\ttwo",three\n', ['["one\\ttwo","three"]']), ("$", '"5" pipe\tx\n', ['["\\"5\\" pipe","x"]']), ("$", '5" pipe\tx,y\n', ['["5\\" pipe","x,y"]']),
    ("$", "b\ta\nString\tString\n1\t2\n", ['["2","1"]']), ("$ FORMAT CSVWithNamesAndTypes", '"b","a"\n"String","String"\n1,2\n', ['["2","1"]']),
    ("$", "b," + " " * 70000 + "a\n1,2\n", ['["2","1"]']),
    ("$ FORMAT CSV", "x,\\N\nx,\\N \nv,Boston  ", ['["x",""]', '["x","\\\\N"]', '["v","Boston  "]']),
], [("$ SETTINGS input_format_with_names_use_header = 0 FORMAT CSVWithNames", "b,a\n1,2\n"), ("$ SETTINGS input_format_csv_detect_header = maybe FORMAT CSV", "1,2\n")])
cases("a UInt32 DEFAULT 42", [("$ SETTINGS input_format_csv_detect_header = FALSE FORMAT CSV", "1\n", ["[1]"])], [("$ SETTINGS input_format_null_as_default = FALSE VALUES (NULL)", ""), ("$ FORMAT CSV", "\\N \n"), ("$ SETTINGS input_format_csv_detect_header = FALSE FORMAT CSV", "a\n1\n")])
cases("t Tuple(x Int8, y Int8)", [], [("$", '{"t":{"x":1,"x":2}}')])

# A line of types under the header, and rows that only look like one.
cases("s String", [
    ("$ FORMAT CSVWithNames", "s\nJSON\nCSV\n", ['["JSON"]', '["CSV"]']), ("$ FORMAT TSVWithNames", "s\nString\nUUID\n", ['["String"]', '["UUID"]']),
    ("$", "s\nString\nx\n", ['["x"]']), ("$", "s\nx\nJSON\n", ['["x"]', '["JSON"]']), ("$ FORMAT CSVWithNamesAndTypes", "s\nString\nDate\n", ['["Date"]']),
], [("$", "s\nJSON\nCSV\n"), ("$ FORMAT CSV", "s\nDate\n"), ("$ FORMAT CSVWithNamesAndTypes", "s\nJSON\nCSV\n"), ("$ FORMAT CSVWithNamesAndTypes", "s\nx\n")])
cases("a String, b LowCardinality(Nullable(String)), t DateTime64(3, 'UTC')", [
    ("$", "b\ta\tt\nLowCardinality(Nullable(String))\tString\tDateTime64(3, \\'UTC\\')\n1\t2\t10000000000\n", ['["2","1","2286-11-20 17:46:40.000"]']),
    ("$ (a, b)", 'x, "one\ttwo"\n', ['["x","one\\ttwo","1970-01-01 00:00:00.000"]']),
], [("$ (a, b)", "a,b\nUInt8,String\n1,2\n"), ("$ (a, b) FORMAT CSVWithNamesAndTypes", "a,b\nString\n1,2\n")])

# SET wins over --set.
create(f"{C}_zone", "d DateTime")
run(OURS + ["--set", "session_timezone=UTC", f"SET session_timezone = 'Asia/Tokyo'; INSERT INTO {C}_zone VALUES ('2026-01-01 10:00:00')"])
check("SET over --set", theirs(f"SELECT toTimeZone(d, 'UTC') FROM {C}_zone") == b"2026-01-01 01:00:00\n")

# A row across many reads.
big = "x\"\n" * 700_000
cases("a UInt32, s String", [("$ FORMAT CSV", "1,\"" + big.replace('"', '""') + "\"\n2,y\n", [json.dumps([1, big]), '[2,"y"]']), ("$", json.dumps({"a": 1, "s": big}) + '\n{"a":2,"s":"y"}', [json.dumps([1, big]), '[2,"y"]'])], [])

# Bare numbers as times: the same as the official client, or refused.
cases("a DateTime('UTC'), b DateTime64(3, 'UTC'), c Date, d Array(DateTime64(3, 'UTC'))", [
    ("$ VALUES (2024, 1700000000123, 20000, []), (0, -5, 0, ['1700000000123']), (1700000000, 1700000000.5, 65535, [])", "",
     ['["1970-01-01 00:33:44","2023-11-14 22:13:20.123","2024-10-04",[]]', '["1970-01-01 00:00:00","1969-12-31 23:59:59.995","1970-01-01",["2023-11-14 22:13:20.123"]]', '["2023-11-14 22:13:20","2023-11-14 22:13:20.500","2149-06-06",[]]']),
    ("$", '{"a":2024,"b":1700000000,"c":19782,"d":[5]}', ['["1970-01-01 00:33:44","1970-01-20 16:13:20.000","2024-02-29",["1970-01-01 00:00:00.005"]]']),
    ("$ FORMAT CSV", "20000,1700000000,20240229,\n1700000000,1700000000123,2024-03-01,\n", ['["1970-01-01 05:33:20","2023-11-14 22:13:20.000","2024-02-29",[]]', '["2023-11-14 22:13:20","2023-11-14 22:13:20.123","2024-03-01",[]]']),
], [("$ (a) FORMAT CSV", x) for x in ("2024\n", "1700000000.5\n", "-5\n", "1700000000123\n")] + [("$ (c) FORMAT CSV", x) for x in ("20000\n", "20240230\n")]
  + [("$", x) for x in ('{"c":70000}', '{"c":1700000000}', '{"a":-5}', '{"b":99999999999999999}')])

B128, B256 = 2 ** 128, 2 ** 256
cases("a UInt128, b UInt256, c Int256, d Array(UInt8), e Array(UInt256), f Int64", [
    ("$ (a, b, c, f) FORMAT CSV", f"{B128 - 1},{B256 - 1},{-B256 // 2},{-2 ** 63}\n", [f"[{B128 - 1},{B256 - 1},{-B256 // 2},[],[],{-2 ** 63}]"]),
    ("$ (e) FORMAT CSV", f'"[{B256 - 1},0]"\n', [f"[0,0,0,[],[{B256 - 1},0],0]"]),
], [(s, d) for col, n in (("a", B128), ("b", B256), ("c", B256 // 2), ("c", -B256 // 2 - 1), ("f", 2 ** 63), ("f", 2 ** 64 + 5), ("d", f"[{B256 + 5}]"), ("e", f"[{B256}]"))
    for s, d in ((f"$ ({col}) FORMAT CSV", f'"{n}"\n'), (f"$ ({col})", f'{{"{col}":{n}}}'), (f"$ ({col}) VALUES ({n})", ""))])

# What the official client refuses.
cases("n UInt8", [
    ("$", '{"n":1},{"n":2},', ["[1]", "[2]"]), ("$", '[{"n":1}{"n":2}]\n', ["[1]", "[2]"]), ("$ FORMAT JSONEachRow", "[]", []),
    ("$ VALUES (1) (2),", "", ["[1]", "[2]"]), ("$", " " * 70000 + '{"n":5}', ["[5]"]),
], [("$", x) for x in ('{"n":1},,{"n":2}', '[{"n":1},]', '[{"n":1}] [{"n":2}]', '[{"n":1}', ',{"n":1}', "\n\n")]
  + [(f"$ VALUES {x}", "") for x in (",(1)", "(1),,(2)", "([1,2)", "(1], (2)", "(k)", "(arrayJoin([1, 2]))", "(arrayJoin(emptyArrayUInt8()))")])
cases("r Array(UInt8)", [("$ VALUES ([1, 2]), ([ 3 ])", "", ["[[1,2]]", "[[3]]"])], [("$ VALUES ([1 2])", "")])
cases("s String", [("$ FORMAT TSV", "\n\n", ['[""]', '[""]']), ("$ FORMAT TSV", "a\\\nb\nc\\\\\nd", ['["a\\nb"]', '["c\\\\"]', '["d"]'])], [])
cases("a DateTime('UTC')", [("$ SETTINGS session_timezone = 'UTC' VALUES (toDateTime('2020-05-01 10:00:00')), ('2020-05-01 11:00:00')", "", ['["2020-05-01 10:00:00"]', '["2020-05-01 11:00:00"]'])], [])
cases("a String, b String", [("$ FORMAT CSVWithNames", "b,a\n1,2\n", ['["2","1"]'])], [("$ FORMAT CSVWithNames", "b,x\n1,2\n")])

# Each row has an identifier of its own.
create(f"{C}_ids", "a UUID, b UUID")
run(OURS + [f"INSERT INTO {C}_ids VALUES " + ", ".join(["(generateUUIDv4(), generateUUIDv4())"] * 250)])
check("random values", theirs(f"SELECT uniqExact(a), uniqExact(b), countIf(a = b) FROM {C}_ids") == b"250\t250\t0\n")

# What the server writes and reads itself, over HTTP: out to a file, and back in.
if len(sys.argv) > 3:
    OURS += ["--http-port", sys.argv[3]]
    D, E = f"{C}_far", f"{C}_far2"
    create(D, "id UInt64, s String, a Array(Nullable(Int32)), m Map(String, UInt8), d Decimal(18, 4), n Nullable(String)")
    create(E, "id UInt64, s String, a Array(Nullable(Int32)), m Map(String, UInt8), d Decimal(18, 4), n Nullable(String)")
    theirs(f"INSERT INTO {D} SELECT number, repeat('x', number % 50), [number, NULL], map('k', number % 200), number / 7, if(number % 3 = 0, NULL, 'v') FROM numbers(300000)")
    for f in ("Parquet", "Arrow", "ArrowStream", "ORC", "Avro"):
        cols = "id, s, n" if f == "Avro" else "*"
        file = run(OURS + [f"SELECT {cols} FROM {D} FORMAT {f}"])
        theirs(f"TRUNCATE TABLE {E}")
        # Three of them say themselves what they are.
        into = f"INSERT INTO {E}" + (" (id, s, n)" if f == "Avro" else "") + (f" FORMAT {f}" if f in ("ArrowStream", "ORC") else "")
        back_file = file.stdout
        back = run(OURS + [into], back_file)
        same = theirs(f"SELECT count(), (SELECT count() FROM (SELECT {cols} FROM {D} EXCEPT SELECT {cols} FROM {E})) FROM {E}")
        check(f, same == b"300000\t0\n", (file.stderr + back.stderr).decode()[:300] + str(same))
    theirs(f"TRUNCATE TABLE {E}")
    run(OURS + ["-f", "parquet", f"INSERT INTO {E} (s, id)"], run(OURS + ["-f", "parquet", "USE system; SET max_threads = 3; SELECT currentDatabase() AS s, getSetting('max_threads') AS id"]).stdout)
    check("USE and SET", theirs(f"SELECT s, id FROM {E}") == b"system\t3\n")
    for f in ("Parquet", "ArrowStream", "Avro"):
        r = run(OURS + [f"SELECT number, throwIf(number = 20000000) AS x FROM numbers(30000000) FORMAT {f}"])
        check(f"{f} that fails halfway", r.returncode == 1 and b"code 395" in r.stderr, r.stderr.decode()[:300])
    # A connection of its own has to be told all that SET changed, and read parameters the same way.
    for sql in ("SET additional_table_filters = {'system.one': 'dummy = 1'}, max_threads = 3; SELECT count() AS c FROM system.one", "SET max_threads = 1e1; SELECT getSetting('max_threads') AS c",
                "SET limit = 7; SELECT number AS c FROM numbers(9)", "SET max_threads = 9; SET max_threads = DEFAULT; SELECT getSetting('max_threads') = 9 AS c",
                "SET limit = 1; SET limit = DEFAULT; SELECT number AS c FROM numbers(3)", "SET offset = 1; SELECT number AS c FROM numbers(3)",
                "SET use_query_cache = 1; SELECT 1 AS c", "SET aggregate_functions_null_for_empty = 1; SELECT sum(1) IS NULL AS c FROM numbers(0)",
                "SET param_q = 'a\\\\tb'; SELECT {q:String} AS c", "SELECT match('5', {x:Array(String)}[1]) AS c", "SELECT {y:String} AS c"):
        args = OURS + ["--set", "max_block_size=99", "--param", "x=['\\\\d+']", "--param", "y=a\\tb\\\\n'c", "-f"]
        there, here = (run(args + [f, sql]) for f in ("parquet", "jsonl"))
        file = run(["clickhouse", "local", "--input-format", "Parquet", "--output-format", "JSONEachRow", "-q", "SELECT * FROM table"], there.stdout)
        check(sql, file.stdout.replace(b'"', b"") == here.stdout.replace(b'"', b"") != b"", str((file, here))[:600])
    r = run(OURS + ["-f", "parquet", "SELECT 1; SELECT 2"])
    check("two results in a file", r.returncode == 1 and b"one result" in r.stderr, r.stderr.decode())
    r = run(OURS + ["-f", "parquet", f"INSERT INTO {E} (id) VALUES (7)"])
    check("VALUES with -f", r.returncode == 0, r.stderr.decode())
    theirs(f"TRUNCATE TABLE {E}")
    run(OURS + [f"INSERT INTO {E} FORMAT Parquet SETTINGS max_threads = 2;"], run(OURS + ["-f", "parquet", "SELECT 'x' AS s"]).stdout)
    check("settings after the format", theirs(f"SELECT count() FROM {E}") == b"1\n")
    r = run(OURS + [f"INSERT INTO {E} FORMAT Parquet"], back_file)
    check("not Parquet", r.returncode == 1 and theirs(f"SELECT count() FROM {E}") == b"1\n", r.stderr.decode()[:300])

print("all good" if not failed else f"{failed} failed")
sys.exit(failed > 0)
