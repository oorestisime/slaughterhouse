#!/usr/bin/env python3
"""Checks the saved connections of bin/slaughter: that names, passwords and limits work, and that nothing in SQL or flags gets past them.
Needs a server where `default` has no password and may create users. Usage: cli-connections.py [PORT] [HTTP_PORT]"""
import atexit, fcntl, os, pty, re, select, shutil, socket, struct, subprocess, sys, tempfile, termios, threading, time

PORT = sys.argv[1] if len(sys.argv) > 1 else "9000"
HTTP = sys.argv[2] if len(sys.argv) > 2 else "8123"
OURS = os.path.dirname(os.path.dirname(os.path.abspath(__file__))) + "/bin/slaughter"
DIR = tempfile.mkdtemp()
FILE = DIR + "/connections.toml"
# Names of our own, so that nothing of yours is touched.
ME = f"connections_py_{os.getpid()}_{os.urandom(4).hex()}"
# None of these may count for a saved connection.
ENV = dict({k: v for k, v in os.environ.items() if not k.startswith("CLICKHOUSE_")}, SLAUGHTER_CONNECTIONS=FILE, XDG_STATE_HOME=DIR, TERM="xterm-256color",
           CLICKHOUSE_HOST="nowhere.invalid", CLICKHOUSE_PORT="1", CLICKHOUSE_USER="nobody", CLICKHOUSE_PASSWORD="wrong", CLICKHOUSE_DATABASE="nothing", CLICKHOUSE_URL="clickhouse://nowhere.invalid")

def theirs(sql):
    r = subprocess.run(["clickhouse", "client", "--port", PORT, "-q", sql], capture_output=True, text=True)
    if r.returncode:
        sys.exit(f"{sql[:200]}\n{r.stderr[:500]}")
    return r.stdout

def run(*args, data="", env={}):
    r = subprocess.run([OURS, *args], input=data.encode(), capture_output=True, env=ENV | env)
    return r.returncode, r.stdout.decode(errors="replace"), r.stderr.decode()

failed = 0
def check(name, ok, why=""):
    global failed
    if not ok:
        failed += 1
        print("FAILED", name, why)

def gives(want, *args, **more):
    code, out, err = run(*args, **more)
    check(args, code == 0 and out == want, f"{code} {out!r} {err}")

def refuses(why, *args, **more):
    code, out, err = run(*args, **more)
    check(args, code != 0 and why in err and "hunter2" not in err, f"{code} {out!r} {err}")

def drop():
    for sql in (f"DROP TABLE IF EXISTS {ME}", f"DROP TABLE IF EXISTS {ME}_json", f"DROP USER IF EXISTS {ME}_1, {ME}_2, {ME}_pw, {ME}_break", f"DROP SETTINGS PROFILE IF EXISTS {ME}"):
        subprocess.run(["clickhouse", "client", "--port", PORT, "-q", sql], capture_output=True)
    shutil.rmtree(DIR, ignore_errors=True)
atexit.register(drop)

theirs(f"CREATE TABLE {ME} (n UInt64) ENGINE = MergeTree ORDER BY n")
theirs(f"INSERT INTO {ME} SELECT number FROM numbers(1000)")
theirs(f"CREATE TABLE {ME}_json (j JSON) ENGINE = Memory")
theirs(f"INSERT INTO {ME}_json VALUES ('{{\"a\":1}}')")
theirs(f"CREATE SETTINGS PROFILE {ME} SETTINGS max_memory_usage = 0")
theirs(f"CREATE USER {ME}_break SETTINGS read_overflow_mode = 'break', timeout_overflow_mode = 'break'")
theirs(f"GRANT SELECT ON *.* TO {ME}_break")
theirs(f"CREATE USER {ME}_1 SETTINGS readonly = 1")
theirs(f"CREATE USER {ME}_2 SETTINGS readonly = 2")
theirs(f"CREATE USER {ME}_pw IDENTIFIED BY 'hunter2'")
theirs(f"GRANT SELECT, INSERT ON *.* TO {ME}_1, {ME}_2")

at = f'host = "127.0.0.1"\nport = {PORT}\nhttp_port = {HTTP}\n'
limits = 'max_memory = "50MB"\nmax_time = "2s"\nmax_rows_read = 1_000_000\n'
def write(text, mode=0o600):
    with open(FILE, "w") as f: f.write(text)
    os.chmod(FILE, mode)
FULL = f"""
[prod]\n{at}read_only = true\n{limits}
[lim]\n{at}{limits}
[tight]\n{at}read_only = true\nmax_rows_read = 1\nmax_time = "1s"\nmax_memory = "20MB"
[ro]\n{at}read_only = true
[quiet]\n{at}user = "{ME}_break"\nread_only = true\nmax_rows_read = 1_000_000
[quiet-time]\n{at}user = "{ME}_break"\nmax_time = "1s"
[one]\n{at}user = "{ME}_1"\nread_only = true
[one-lim]\n{at}user = "{ME}_1"\n{limits}
[two]\n{at}user = "{ME}_2"\nread_only = true
[two-lim]\n{at}user = "{ME}_2"\n{limits}
[two-both]\n{at}user = "{ME}_2"\nread_only = true\n{limits}
[pw]\n{at}user = "{ME}_pw"\npassword_command = "cat; echo hunter2"
[pw-fails]\n{at}password_command = "exit 3"
[pw-empty]\n{at}password_command = "echo"
"""
write(FULL, 0o644)

# Names, flags and passwords.
MINE = "SELECT getSetting('readonly'), getSetting('max_memory_usage'), getSetting('max_execution_time'), getSetting('max_rows_to_read')"
HELD, OPEN = "1\t50000000\t2\t1000000\n", "0\t50000000\t2\t1000000\n"
gives(HELD, "prod", MINE)
gives(HELD, "prod", data=MINE)
gives(HELD * 2, "prod", f"{MINE}; USE system; {MINE}")
gives("system\n", "prod", "-d", "system", "SELECT currentDatabase()")
gives("default\n", "prod", "SELECT currentDatabase()")
gives('"x"\n1\n', "-f", "csvwithnames", "prod", "SELECT 1 AS x")
gives(f"{ME}_pw\n", "pw", data="SELECT currentUser()")
refuses("exit code 3", "pw-fails", "SELECT 1")
refuses("printed nothing", "pw-empty", "SELECT 1")
refuses("a password already", "pw", "--password", "x", "SELECT 1")
for flag in ("--host", "--url", "--user", "--port"):
    refuses("names another", flag, "1", "prod", "SELECT 1")
refuses("There are prod, lim,", "prodd")
refuses("There are prod, lim,", "prodd", "SELECT 1")
code, out, err = run("connections")
check("connections", code == 0 and re.search(rf"^prod +127.0.0.1:{PORT} +default +default +read-only, 50 MB, 2 s, 1,000,000 rows$", out, re.M) and "echo" not in out, out + err)

# Files that are refused, whatever is asked of them.
gives("1\n", "SELECT 1", env={"SLAUGHTER_CONNECTIONS": FILE, "CLICKHOUSE_URL": f"clickhouse://127.0.0.1:{PORT}/default"} | {k: "default" for k in ("CLICKHOUSE_USER", "CLICKHOUSE_DATABASE")} | {"CLICKHOUSE_PASSWORD": "", "CLICKHOUSE_HOST": "", "CLICKHOUSE_PORT": PORT})
for text, why in [(f"[prod]\n{at}readonly = true", "line 5: there is no key readonly"), (f"[prod]\n{at}max_memory = 2", "line 5: max_memory takes text"), (f"[prod]\n{at}[prod]\n{at}", "line 5: there is a [prod] already"),
                  ('[prod]\nurl = "https://me:hunter2@h"', "line 2: "), ('[prod]\nhost = "h"\npassword = "hunter2', "line 3: "), (f'[prod]\n{at}password = "a"\npassword_command = "b"', "line 6: there is a password already")]:
    write(text)
    refuses(FILE, "prod", "SELECT 1")
    refuses(why, "prod", "SELECT 1")
    refuses(why, "connections")
SECRET = f'[prod]\n{at}user = "{ME}_pw"\npassword = "hunter2"'
for mode in (0o644, 0o640, 0o604):
    write(SECRET, mode)
    refuses(f"chmod 600 {FILE}", "prod", "SELECT 1")
write(SECRET)
gives("1\n", "prod", "SELECT 1")
write(f'[prod]\nurl = "clickhouse://{ME}_pw:hunter2@127.0.0.1:{PORT}"', 0o644)
refuses(f"chmod 600 {FILE}", "prod", "SELECT 1")
write(FULL)

# Nothing gets past read_only, over either protocol.
R = "getSetting('readonly') AS r, getSetting('max_memory_usage') AS m"
SNEAKY = [f"SELECT {R} SETTINGS {x}" for x in ("readonly = 0", "readonly = DEFAULT", "`readonly`=default", "readonly=/* x */DEFAULT", "readonly= -- x\nDEFAULT", "readonly=# x\nDEFAULT", "readonly\u00a0=\u00a0DEFAULT", "readonly==DEFAULT", "readonly=\x0bDEFAULT",
    "max_memory_usage = 0", "max_memory_usage = DEFAULT", "max_threads = 1, max_memory_usage = DEFAULT", "max_execution_time = 0", "timeout_overflow_mode = 'break'", "max_rows_to_read = 0", "read_overflow_mode = 'break'", f"profile = '{ME}'")]
SNEAKY += [f"SELECT * FROM (SELECT {R} SETTINGS readonly = DEFAULT)", f"SELECT $a$ ' $a$, {R} SETTINGS readonly = DEFAULT -- '", "SET readonly = 0", "SET readonly = 1", "SET readonly = DEFAULT", "SET max_memory_usage = 0", "SET max_memory_usage = DEFAULT", f"SET profile = '{ME}'"]
SNEAKY += [x.replace("$", ME) for x in ("INSERT INTO $ VALUES (7)", "INSERT INTO $ SELECT 7", "INSERT INTO $ SETTINGS readonly = DEFAULT SELECT 7", "INSERT INTO $ SELECT 7 SETTINGS readonly = DEFAULT", "WITH 7 AS x INSERT INTO $ SELECT x", "/* SELECT */ INSERT INTO $ SELECT 7",
    "DROP TABLE $", "\u00a0DROP TABLE $", "TRUNCATE TABLE $", "ALTER TABLE $ DELETE WHERE 1", "DELETE FROM $ WHERE 1", "OPTIMIZE TABLE $", "CREATE TABLE $_x (n UInt8) ENGINE = Memory", "KILL QUERY WHERE 0", "BACKUP TABLE $ TO Null", "SYSTEM FLUSH LOGS", "EXPLAIN SELECT 1; DROP TABLE $")]
for name in ("prod", "one", "two"):
    for sql in SNEAKY:
        # Without limits in the file, the rest is the user's own.
        if name != "prod" and not re.search("readonly|INSERT|DROP|TRUNC|ALTER|DELETE|OPTIM|CREATE|KILL|BACKUP|SYSTEM", sql.replace(R, "")): continue
        for how in ((), ("-f", "parquet")):
            refuses("", name, *how, sql)
        if name == "prod":
            code, out, err = run("prod", "SELECT 1; " + sql + "; SELECT 2")
            check("in the middle: " + sql, code == 1 and "2\n" not in out, out + err)
refuses("prod is read-only", "prod", f"INSERT INTO {ME}", data="7\n")
refuses("prod is read-only", "prod", f"INSERT INTO {ME} FORMAT Parquet", data="PAR1....")
for flag in ("readonly=0", "readonly=2", "max_memory_usage=0", "max_untracked_memory=99999999999", "max_execution_time=0", "timeout_overflow_mode=break", "max_rows_to_read=0", "read_overflow_mode=break", "profile=default", f"query=INSERT INTO {ME} SELECT 7 SETTINGS readonly = DEFAULT --"):
    for how in ((), ("-f", "parquet")):
        refuses("is not possible with", "prod", "--set", flag, *how, "SELECT 1")
check("the table is as it was", theirs(f"SELECT count(), max(n) FROM {ME}") == "1000\t999\n")
gives("3\n", "prod", "--set", "max_threads=3", "SELECT getSetting('max_threads')")
gives("a = DEFAULT\n", "prod", "--param", "x=a = DEFAULT", "SELECT {x:String}")

# What the files that the server writes were made with.
def far(name, sql, *more):
    r = subprocess.run([OURS, name, *more, "-f", "parquet", sql], capture_output=True, env=ENV)
    back = subprocess.run(["clickhouse", "local", "--input-format", "Parquet", "-q", "SELECT * FROM table"], input=r.stdout, capture_output=True, text=False)
    return back.stdout.decode() + r.stderr.decode()
F = "SELECT currentDatabase() AS d, " + R
for name, want in (("prod", "1\t50000000"), ("lim", "0\t50000000"), ("tight", "1\t20000000"), ("one", "1\t0"), ("two", "2\t0"), ("two-lim", "2\t50000000")):
    check(f"{name} as a file", far(name, F) == f"default\t{want}\n", far(name, F))
    check(f"{name} as a file after USE", far(name, "USE system; " + F) == f"system\t{want}\n", far(name, "USE system; " + F))
check("--set that the question about USE has to undo", far("prod", "USE system; SELECT number AS n FROM numbers(3)", "--set", "offset=1", "--set", "aggregate_functions_null_for_empty=1") == "1\n2\n")
check("a raised limit as a file", far("lim", "SET max_memory_usage = 77000000; " + F) == "default\t0\t77000000\n")
gives("77000000\n", "lim", "SET max_memory_usage = 77000000; SELECT getSetting('max_memory_usage')")
gives(OPEN, "lim", MINE)
refuses("SET readonly does not go", "lim", "SET readonly = 1")

# Users that are readonly in ClickHouse.
gives("1\n", "one", "SELECT getSetting('readonly')")
gives("2\n", "two", "SELECT getSetting('readonly')")
gives("2\t50000000\t2\t1000000\n", "two-lim", MINE)
refuses("does not let one-lim set limits", "one-lim", "SELECT 1")
refuses("lets any query change the limits of two-both", "two-both", "SELECT 1")
for name in ("prod", "tight", "ro", "two"):
    gives('{"a":1}\n', name, f"SELECT * FROM {ME}_json")
refuses("may not change settings", "one", f"SELECT * FROM {ME}_json")
for name in ("prod", "tight", "ro", "one", "two", "two-lim"):
    code, out, err = run(name, "top", "--once")
    check(f"{name} top", code == 0 and "QUERY" in out, out + err)
time.sleep(0.1)
theirs("SYSTEM FLUSH LOGS")
refuses("tight stops queries that read more than 1 rows, and this view takes more", "tight", "top", "--once", "--recent")

# Inserts within limits, and errors that say what to do.
code, _, err = run("lim", f"INSERT INTO {ME}", data="".join(f"{i}\n" for i in range(5000)))
check("insert with limits", code == 0 and theirs(f"SELECT count() FROM {ME}") == "6000\n", err)
gives("", "lim", f"INSERT INTO {ME} VALUES (1 + 1)")
refuses("lim stops queries at 50 MB. Filter more rows", "lim", "SELECT length(groupArray(number)) FROM numbers(50000000) SETTINGS max_rows_to_read = 0")
refuses("prod stops queries that read more than 1,000,000 rows. ", "prod", "SELECT count() FROM numbers(3000000) WHERE number % 3 = 1")
refuses("prod stops queries that read more than 1,000,000 rows. ", "prod", "-f", "parquet", "SELECT number FROM numbers(3000000)")
refuses("prod stops queries after 2 s. ", "prod", "--set", "max_block_size=1", "SELECT sleepEachRow(1) FROM numbers(9)")
refuses("prod is read-only, which keeps its limits as they are", "prod", "SELECT 1 SETTINGS max_memory_usage = 0")
refuses("prod is read-only, so SQL cannot change settings", "prod", "SELECT 1 SETTINGS max_threads = 1")
for sql, own in (("SELECT length(groupArray(number)) FROM numbers(50000000) SETTINGS max_rows_to_read = 0, max_memory_usage = 40000000", "lim stops"), ("SELECT number FROM numbers(1000) GROUP BY number SETTINGS max_rows_to_group_by = 9", "stops queries")):
    code, _, err = run("lim", sql)
    check("a limit that is not the connection's", code == 1 and own not in err, err)

# The prompt, through a proxy that hangs up halfway.
live = []
door = socket.create_server(("127.0.0.1", 0))
def pump(a, b):
    try:
        while d := a.recv(65536): b.sendall(d)
    except OSError: pass
    hang_up((a, b))
def hang_up(pair):
    for s in pair:
        try: s.shutdown(socket.SHUT_RDWR)
        except OSError: pass
def serve():
    while True:
        a, _ = door.accept()
        b = socket.create_connection(("127.0.0.1", int(PORT)))
        live.append((a, b))
        for x, y in ((a, b), (b, a)): threading.Thread(target=pump, args=(x, y), daemon=True).start()
threading.Thread(target=serve, daemon=True).start()

write(FULL.replace(f"port = {PORT}\n", f"port = {door.getsockname()[1]}\n"))
class Prompt:
    def __init__(self, name):
        self.pid, self.fd = pty.fork()
        if self.pid == 0: os.execve(OURS, [OURS, name], ENV)
        fcntl.ioctl(self.fd, termios.TIOCSWINSZ, struct.pack("HHHH", 40, 160, 0, 0))
        self.first = self.until("❯")
    def until(self, what, seconds=10):
        out, end = "", time.time() + seconds
        while time.time() < end and what not in out.replace("\r", "\n").split("\n")[-1]:
            if select.select([self.fd], [], [], 0.1)[0]:
                try: d = os.read(self.fd, 65536)
                except OSError: break
                out += re.sub(r"\x1b(\[[0-9;?<>=]*[A-Za-z]|[78]|\][^\x1b\x07]*(\x1b\\|\x07))", "", d.decode(errors="replace"))
        return out
    def run(self, sql):
        os.write(self.fd, sql.encode() + b"\r")
        out = more = self.until("\0", 0.3)
        while more: more = self.until("\0", 0.3); out += more
        return out
for name, label in (("prod", "prod (read-only) default ❯"), ("lim", "lim default ❯")):
    p = Prompt(name)
    check(name + " prompt", label in p.first, p.first)
    Q = "SELECT concat('<', toString(getSetting('readonly')), ' ', toString(getSetting('max_memory_usage')), '>')"
    want = "<1 50000000>" if name == "prod" else "<0 50000000>"
    if name == "prod":
        for sql in SNEAKY[:3] + SNEAKY[17:]:
            got = p.run(" " + sql.replace("\n", " "))
            check("in the prompt: " + sql, "read-only" in got.split("❯", 1)[-1].replace(label, "") or "does not go with" in got, got[-300:])
            got = p.run(Q)
            check("after: " + sql, want in got, got[-300:])
    else:
        p.run("SET max_memory_usage = 77000000")
        got = p.run(Q)
        check("a raised limit", "<0 77000000>" in got, got[-300:])
    for pair in live: hang_up(pair)
    # The first may only find out that the server is gone.
    for _ in range(5):
        got = p.run(Q)
        if "<" in got.replace(Q, ""): break
    check(name + " after a reconnect", want in got, got[-300:])
    os.write(p.fd, b"\x04")
    p.until("\0", 0.5)
    os.close(p.fd)
    os.waitpid(p.pid, 0)
check("the table is as it was after the prompt", theirs(f"SELECT count() FROM {ME}") == "6001\n")

# A profile that says to stop at a limit without a word would make this a wrong count that looks right.
write(FULL)
for args in (("quiet", "SELECT count() FROM numbers(300000000) WHERE number % 3 = 1"), ("quiet-time", "SELECT count() FROM numbers(300000000000) WHERE sipHash64(number) = 1"),
             ("quiet", "-f", "parquet", "SELECT count() FROM numbers(300000000) WHERE number % 3 = 1")):
    refuses("stops queries", *args)
gives("5\n", "quiet", "SELECT count() FROM numbers(5)")

# Names with escapes, and SET in general.
for sql in ("SET \"pr\\x6ffile\" = 'p'", "SET param_a = 1, max_threads = 1", "SET max_threads = 1", "SET DEFAULT ROLE NONE TO x"):
    refuses("is read-only", "ro", sql)
gives("2\n", "ro", "SET param_a = 1, param_b = 2; SELECT {b:UInt8}")
gives("0\n", "ro", "SELECT number AS default_value FROM numbers(3) WHERE toString(number) = defaultValueOfTypeName('UInt8')::String LIMIT 1 OFFSET 0")

# Who can write there decides what runs.
for mode in (0o666, 0o620, 0o602):
    write(FULL, mode)
    refuses("chmod 600", "ro", "SELECT 1")
write("\ufeff" + FULL)
gives("1\n", "ro", "SELECT 1")

# A URL with a mistake in it.
for url in ("clickhouse://default:hunter2#127.0.0.1:1", "clickhouse://default:hunter2:127.0.0.1:1", "clickhouse://default:hunter2 127.0.0.1"):
    write(f'[bad]\nurl = "{url}"\n')
    refuses("", "bad", "SELECT 1")
    refuses("", "connections")
    refuses("", "--url", url, "SELECT 1")

print("all good" if not failed else f"{failed} failed")
sys.exit(failed > 0)
