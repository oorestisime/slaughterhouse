#!/usr/bin/env python3
"""Runs queries as two agents and as a person at the same time, and checks that `slaughter top` tells them apart.
Given the HTTP port, also over HTTP and with odd names. Usage: cli-labels.py [PORT] [HTTP_PORT]"""
import atexit, fcntl, os, pty, re, select, socket, struct, subprocess, sys, termios, time

PORT = sys.argv[1] if len(sys.argv) > 1 else "9000"
HTTP = sys.argv[2] if len(sys.argv) > 2 else None
OURS = [os.path.dirname(os.path.dirname(os.path.abspath(__file__))) + "/bin/slaughter", "--port", PORT] + (["--http-port", HTTP] if HTTP else [])
# A name of our own, by which to find these queries among others.
MARK = f"labels_{os.getpid()}_{os.urandom(4).hex()}"
os.environ.pop("SLAUGHTER_AGENT", None)

failed = 0
def check(name, ok, why=""):
    global failed
    if not ok:
        failed += 1
        print("FAILED", name, why)

def run(*args):
    r = subprocess.run(OURS + list(args), capture_output=True, text=True)
    if r.returncode:
        sys.exit(f"{args}\n{r.stderr[:500]}")
    return r.stdout

def top(words, *args):
    """The names of agents in one look, a row each, or None without such a column."""
    lines = run("top", "--once", "--filter", f"{MARK} {words}", *args).split("\n")
    head = lines[2]
    if "AGENT" not in head:
        return None if "SELECT" in "".join(lines) else []
    return sorted(l[head.index("AGENT"):].split("  ")[0].strip() for l in lines[3:] if "SELECT" in l)

def screen(keys, *args, seconds=9):
    """What a terminal of 80 columns gets, from the last picture."""
    pid, fd = pty.fork()
    if pid == 0:
        os.environ["TERM"] = "xterm-256color"
        os.environ["NO_COLOR"] = "1"
        os.execv(OURS[0], OURS + ["top", *args])
    fcntl.ioctl(fd, termios.TIOCSWINSZ, struct.pack("HHHH", 24, 80, 0, 0))
    out, end = b"", time.time() + seconds
    keys = list(keys)
    at = time.time() + 1.5
    while time.time() < end:
        if keys and time.time() > at:
            os.write(fd, keys.pop(0))
            at = time.time() + 0.5
        if select.select([fd], [], [], 0.1)[0]:
            out += os.read(fd, 65536)
    os.write(fd, b"\x03")
    os.close(fd)
    os.waitpid(pid, 0)
    return re.sub(r"\x1b\[[?0-9;]*[a-zA-Z]", "", out.decode(errors="replace").split("\x1b[H")[-1])

# The same query from everyone, for as long as it takes to look a few times.
SLOW = f"SELECT sum(sleepEachRow(0.1)) AS {MARK} FROM numbers(80) SETTINGS max_block_size = 1, max_threads = 1"
def start(*args):
    return subprocess.Popen(OURS + [*args, SLOW], stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)

going = [start("--agent", "claude"), start("--agent", "claude"), start("--agent", "codex"), start()]
want = ["", "claude", "claude", "codex"]
if HTTP:
    going.append(start("--agent", "codex", "-f", "parquet"))
    want.append("codex")
    # Anybody can say to be anyone.
    odd = socket.create_connection(("localhost", int(HTTP)))
    odd.sendall(b"POST / HTTP/1.1\r\nHost: x\r\nConnection: close\r\nUser-Agent: slaughter/\x1b[31m\xff" + b"z" * 500 + b"\r\nContent-Length: %d\r\n\r\n%s" % (len(SLOW), SLOW.encode()))
    want.append("\\x1b[31m�zzzzzz…")
want.sort()
end = time.time() + 4
while (seen := top("") or []) != want and time.time() < end:
    pass
check("running now", seen == want, f"{seen}, not {want}")
check("agents, running", top("agents") == [x for x in want if x], top("agents"))
check("agent:CLAU, running", top("agent:CLAU") == ["claude", "claude"], top("agent:CLAU"))
check("-agent, running", top("-agent") is None, top("-agent"))
for p in going:
    err = p.communicate()[1]
    check("the queries", p.returncode == 0, err.decode()[:300])
if HTTP:
    while odd.recv(65536):
        pass

run("SYSTEM FLUSH LOGS query_log")
# The same query once for each who ran it, and once more as Parquet, which has another shape.
recent = sorted(set(want))
got = top("", "--recent")
check("recent", got and sorted(set(got)) == recent and got.count("claude") == 1 and got.count("") == 1, got)
check("agents, recent", set(top("agents", "--recent")) == set(recent) - {""}, top("agents", "--recent"))
check("agent:codex, recent", set(top("agent:codex", "--recent")) == {"codex"}, top("agent:codex", "--recent"))
check("-agent, recent", top("-agent", "--recent") is None, top("-agent", "--recent"))
check("agent:nobody", top("agent:nobody", "--recent") == [], top("agent:nobody", "--recent"))

# The assistant of clickhouse-client says so in a comment, and may ask about the server as `top` itself does.
subprocess.run(["clickhouse", "client", "--port", PORT, "--log_comment", "clickhouse-ai-agent", "-q", f"SELECT count() AS {MARK} FROM system.disks, system.processes"], stdout=subprocess.DEVNULL)
run("SYSTEM FLUSH LOGS query_log")
check("clickhouse-ai, recent", top("agent:clickhouse-ai", "--recent") == ["clickhouse-ai"], top("agent:clickhouse-ai", "--recent"))

# The row that is open is the agent's, also after another look at the log, which comes after 5 seconds.
for who in ("claude", ""):
    rows = [l for l in run("top", "--once", "--recent", "--filter", MARK).split("\n")[2:] if "SELECT" in l or "AGENT" in l]
    at = rows[0].index("AGENT")
    down = next(i for i, l in enumerate(rows[1:]) if l[at:].split("  ")[0].strip() == who)
    seen = screen([b"\x1b[B"] * down + [b"\r"], "--recent", "--filter", MARK)
    check(f"details of {who or 'a person'}", re.search(r"Runs +\d+ in the last", seen) and (re.search(r"Agent +claude", seen) if who else "Agent" not in seen), seen)

# A user with the rights from the README, who may change no setting.
USER = f"{MARK}_user"
atexit.register(lambda: subprocess.run(OURS + [f"DROP USER IF EXISTS {USER}"], capture_output=True))
run(f"CREATE USER {USER} SETTINGS readonly = 1; " + "; ".join(f"GRANT SELECT ON system.{t} TO {USER}" for t in ("processes", "merges", "query_log", "events")))
p = start("--agent", "claude")
time.sleep(1)
check("readonly, running", top("agent:claude", "-u", USER) == ["claude"], top("agent:claude", "-u", USER))
check("readonly, recent", "claude" in (top("", "-u", USER, "--recent") or []))
p.terminate()
p.wait()

print("all good" if not failed else f"{failed} failed")
sys.exit(failed > 0)
