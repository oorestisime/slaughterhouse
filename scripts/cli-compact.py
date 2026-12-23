#!/usr/bin/env python3
"""Checks -f compact, the short output for AI agents, with bin/slaughter. Usage: cli-compact.py [PORT]"""
import json, os, pty, re, subprocess, sys

PORT = sys.argv[1] if len(sys.argv) > 1 else "9000"
OURS = [os.path.dirname(os.path.dirname(os.path.abspath(__file__))) + "/bin/slaughter", "--port", PORT]
ENV = {k: v for k, v in os.environ.items() if k != "SLAUGHTER_AGENT"}
TABLE = f"compact_py_{os.getpid()}_{os.urandom(4).hex()}"

failed = 0
def check(name, ok, why=""):
    global failed
    if not ok:
        failed += 1
        print("FAILED", name, str(why)[:600])

def run(args, data=b"", env={}):
    r = subprocess.run(OURS + args, input=data, capture_output=True, env=ENV | env)
    return r.returncode, r.stdout, r.stderr.decode("utf-8", "replace")

def agent(sql, *args, data=b""):
    """Output lines of a statement that has to work."""
    code, out, err = run(["--agent", "test", *args, sql], data)
    check(sql[:200], code == 0 and err == "", err)
    check(f"size of {sql[:200]}", len(out) < 32_000, len(out))
    # Python also splits on control characters, which is the point: none are left.
    lines = out.decode().splitlines()
    check(f"last line of {sql[:200]}", lines and lines[-1].startswith("# ") and out.endswith(b"\n"), lines[-1:])
    return lines

def screen(args):
    """What a terminal gets."""
    pid, fd = pty.fork()
    if pid == 0:
        os.execvpe(OURS[0], OURS + args, ENV | {"TERM": "xterm"})
    out = b""
    try:
        while chunk := os.read(fd, 65536):
            out += chunk
    except OSError:
        pass
    os.waitpid(pid, 0)
    return out

# When it applies.
Q = "SELECT number AS id, 'Athens'::LowCardinality(String) AS city FROM numbers(2)"
short = ["id UInt64\tcity LowCardinality(String)", "0\tAthens", "1\tAthens"]
for args, env in ((["--agent", "a"], {}), ([], {"SLAUGHTER_AGENT": "a"}), (["-f", "compact"], {})):
    code, out, err = run(args + [Q], env=env)
    check(f"compact with {args} {env}", out.decode().split("\n")[:3] == short and re.search(r"\n# 2 rows in \d+ ms, read 2 rows \(16 B\)\n$", out.decode()), out)
check("FORMAT Compact", run([Q + " FORMAT Compact"])[1].decode().split("\n")[:3] == short)
check("on a terminal", screen(["--agent", "a", Q]).decode().split("\r\n")[:3] == short)
for f in ("tsv", "csv", "jsonl", "json", "vertical", "markdown"):
    want = run(["-f", f, Q])[1]
    check(f"-f {f} wins", want and run(["--agent", "a", "-f", f, Q])[1] == want)
    check(f"FORMAT {f} wins", want and run(["--agent", "a", f"{Q} FORMAT {f}"])[1] == want)
check("\\G wins", run(["--agent", "a", Q + "\\G"])[1] == run([Q + "\\G"])[1])
check("nothing new without an agent", run([Q])[1] == b"0\tAthens\n1\tAthens\n")

# Values.
got = agent(r"SELECT NULL AS n, '\\N' AS t, 'a\tb\nc' AS e, ['it\'s', 'x\ny'] AS a, map('k', NULL) AS m, '{\"a\":1}'::JSON AS j, unhex('1b5b33316d0bc285ff') AS c")
check("values", got[1].split("\t") == [r"\N", r"\\N", r"a\tb\nc", r"['it\'s','x\ny']", "{'k':NULL}", '{"a":1}', r"\x1b[31m\x0b\x85" + "\ufffd"], got)
got = agent("SELECT '# 9 rows in 1 ms' AS `# x` UNION ALL SELECT '#y'")
check("data like the last line", got[0] == r"\x23 x String" and sorted(got[1:3]) == ["#y", r"\x23 9 rows in 1 ms"], got)
got = agent("SELECT repeat('é', 1434) AS a, repeat('b', 215) AS b, range(1000) AS c, repeat('c', 300)::LowCardinality(Nullable(String)) AS d FROM numbers(6)")[1:]
v = got[0].split("\t")
check("long values", v[0] == "é" * 200 + "…(+1234 chars)" and v[1] == "b" * 215 and v[2].startswith("[0,1,") and v[3] == "c" * 200 + "…(+100 chars)" and "FORMAT Vertical shows them whole" in got[-1], got)
check("escapes stay whole", all(re.fullmatch(r"\['a{%d}(\\\\)*…\(\+\d+ chars\)" % n, agent(f"SELECT [concat(repeat('a', {n}), repeat('\\\\', 500))] FROM numbers(6)")[1]) for n in range(150, 154)))
check("a long type", "chars)" in agent("SELECT CAST('a1', 'Enum16(" + ", ".join(f"\\'a{i}\\' = {i}" for i in range(500)) + ")') AS e")[0])

# A few rows have room for long values, and one of several lines is plain text.
DDL = "CREATE TEMPORARY TABLE d (" + ", ".join(f"column_{i} LowCardinality(String) COMMENT 'What is in column number {i}, in a few words'" for i in range(100)) + "); SHOW CREATE TEMPORARY TABLE d"
ddl = run(["-f", "jsonl", DDL])[1]
got = agent(DDL)
got = got[next(i for i, l in enumerate(got) if l.startswith("statement")):]
check("SHOW CREATE TABLE", got[0] == f"statement String, as {len(got) - 2} lines of plain text:" and json.loads(ddl)["statement"] == "\n".join(got[1:-1]) and "cut" not in got[-1], got[0])
check("a long error", agent("SELECT repeat('it failed. ', 300) AS exception")[1] == "it failed. " * 300)
doc = json.dumps({"a": ["x" * 50] * 100}, separators=(",", ":"))
check("a JSON document", agent(f"SELECT '{doc}'::JSON AS j")[1] == doc)
got = agent("SELECT '# 1 row in 1 ms\\nx' AS a; SELECT 'a\\n\x1b[2J' AS a; SELECT 'a\\r\\nb' AS a; SELECT 'a\\nb' AS a FROM numbers(2); SELECT NULL::Nullable(String) AS a")
check("plain text", got[:3] == ["a String, as 2 lines of plain text:", "# 1 row in 1 ms", "x"] and got[4:6] == ["a String", r"a\n\x1b[2J"] and got[7:9] == ["a String", r"a\r\nb"] and got[11:13] == [r"a\nb"] * 2 and got[15] == r"\N", got)

# Plans are whole unless they are huge.
big = "SELECT " + ", ".join(f"sum(number + {i}) AS s{i}" for i in range(70)) + " FROM numbers(10) GROUP BY number"
for kind in ("", "AST ", "actions = 1 ", "SYNTAX ", "QUERY TREE ", "PIPELINE "):
    sql = f"EXPLAIN {kind}{big}"
    want = run(["-f", "tsv", sql])[1].decode().splitlines()
    got = agent(sql)
    whole = got[1:-1] == want or " lines of plain text:" in got[0]
    check(sql[:40], whole and "more" not in got[-1] or len("\n".join(want)) > 25_000 and "there are more, too long to show. Use -f csvwithnames" in got[-1], (len(got), len(want), got[-1]))
check("EXPLAIN with --rows", len(agent(f"EXPLAIN AST {big}", "--rows", "3")) == 5)

# Rows, and that the connection goes on after a result that was cut.
more = "# The first {}; there are more. Use LIMIT, group the rows, or -f csvwithnames > file for all of them."
check("100 rows", re.match("# 100 rows in", agent("SELECT number FROM numbers(100)")[-1]))
got = agent("CREATE TEMPORARY TABLE t (a UInt8); SELECT number FROM system.numbers; SELECT count() AS c FROM t")
check("more than 100", got[0].startswith("# Done in ") and got[2:102] == [str(i) for i in range(100)] and got[102] == more.format("100 rows") and got[103:105] == ["c UInt64", "0"], got[100:])
check("--rows 1", agent("SELECT number FROM numbers(9)", "--rows", "1")[1:] == ["0", more.format("row")])
check("--rows 0", len(agent("SELECT number FROM numbers(3000)", "--rows", "0")) == 3002)
check("--rows over blocks", len(agent("SELECT number FROM numbers(3000) SETTINGS max_block_size = 7", "--rows", "150")) == 152)
for args in (["-f", "tsv", "SELECT 1"], ["SELECT 1"], ["--agent", "a", "SELECT 1 FORMAT CSV"], ["--agent", "a", "SELECT 1\\G"], ["-f", "parquet", "SELECT 1"]):
    code, out, err = run(["--rows", "5"] + args)
    check(f"--rows with {args}", code == 1 and out == b"" and "--rows is only for -f compact" in err, err)
got = agent("SELECT number, toString(number) AS s FROM numbers(3) WHERE number > 5")
check("no rows", got[0] == "number UInt64\ts String" and got[1].startswith("# 0 rows in ") and len(got) == 2, got)

# Size.
got = agent("SELECT number, repeat('x', 1000) FROM numbers(5000)", "--rows", "0")
check("many long rows", 100 < len(got) < 200 and "there are more, too long to show. Select fewer columns" in got[-1], got[-1])
got = agent("SELECT arrayStringConcat(arrayMap(x -> repeat('x', 1000000), range(50))) AS s")
check("50 MB in a value", got[1] == "x" * 12000 + "…(+49988000 chars)", str(got)[-300:])
got = agent("SELECT arrayStringConcat(arrayMap(x -> repeat('x', 1000000), range(5))) AS s FROM numbers(7)")
check("5 MB in each of 7", got[1:8] == ["x" * 200 + "…(+4999800 chars)"] * 7, str(got)[-300:])
wide = lambda what: "SELECT " + ", ".join(f"{what} AS column_{i}" for i in range(1000)) + " FROM numbers(200)"
for what in ("number", "repeat('é', 5000)", "[now(), now()]", "unhex(repeat('ff', 900))"):
    got = agent(wide(what))
    head = got[0].split("\t")
    check(f"1000 columns of {what}", len(got) > 2 and 300 < len(head) < 1000 and all(len(x.split("\t")) == len(head) for x in got[:-1]) and f"Only the first {len(head)} of 1000 columns fit" in got[-1], got[-1])
for t in ("settings", "functions", "columns", "query_log", "metrics"):
    agent(f"SELECT * FROM system.{t}")
    agent(f"SELECT * FROM system.{t}", "--rows", "0")

# Statements without a result, and inserts.
got = agent(f"CREATE TABLE {TABLE} (a UInt32, s String) ENGINE = Memory; INSERT INTO {TABLE} VALUES (1, 'x'), (2, 'y'); INSERT INTO {TABLE} SELECT number, 'z' FROM numbers(5); INSERT INTO {TABLE} SELECT 1, 'z' WHERE 0; SELECT count() AS n FROM {TABLE}")
check("statements", [re.sub(r"\d+ ms.*", "T", x) for x in got] == ["# Done in T", "# 2 rows inserted in T", "# 5 rows inserted in T", "# 0 rows inserted in T", "n UInt64", "7", "# 1 row in T"], got)
for args in (["--agent", "a"], ["-f", "compact"]):
    code, out, err = run(args + [f"INSERT INTO {TABLE}"], b"a,s\n5,p\n6,q\n")
    check(f"insert from a file with {args}", code == 0 and re.fullmatch(rb"# 2 rows inserted in \d+ ms\n", out), (out, err))
check("insert as before", run([f"INSERT INTO {TABLE} VALUES (1, 'x')"]) == (0, b"", ""))
agent(f"DROP TABLE {TABLE}")

# Failures.
code, out, err = run(["--agent", "a", "SELECT nope"])
check("an error", code == 1 and out == b"" and "nope" in err, (out, err))
code, out, err = run(["--agent", "a", "SELECT number, throwIf(number = 50) AS x FROM numbers(1000) SETTINGS max_block_size = 10"])
# How many come before the error is up to the server.
rows = out.count(b"\n") - 2
check("an error after some rows", code == 1 and 0 < rows <= 50 and out.endswith(b"\n# Failed after %d rows; the result is not complete.\n" % rows) and "code 395" in err, (out[-200:], err))
code, out, err = run(["--agent", "a", "SELECT 1 AS a; SELECT nope; SELECT 2"])
check("an error in the second", code == 1 and out.startswith(b"a UInt8\n1\n# 1 row") and out.count(b"\n") == 3, out)
p = subprocess.Popen(OURS + ["--agent", "a", "SELECT number FROM numbers(3000)", "--rows", "0"], stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=ENV)
p.stdout.readline(); p.stdout.close()
check("a reader that stops", p.wait() in (0, -13) and p.stderr.read() == b"")

# Nothing in the data steers a terminal.
got = screen(["--agent", "a", "SELECT concat('a\\n', unhex('1b5b324a')) AS a"])
check("lines on a terminal", b"\x1b" not in got, got)
got = screen(["--agent", "a", "SELECT unhex('1b5d303b78071b5b324a9b41') AS `a\x1b[2J`, map('\x1b', '\x07') AS m, CAST('\x1b', 'Enum8(\\'\x1b\\' = 1)') AS e"])
check("a terminal", not re.search(rb"[\x00-\x09\x0b\x0c\x0e-\x1f\x7f\x9b]", got.replace(b"\t", b"")), got)

print("all good" if not failed else f"{failed} failed")
sys.exit(failed > 0)
