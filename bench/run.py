"""Runs every client on every workload in alternating order and writes bench/results.json.
Usage: python3 bench/run.py [ROUNDS [WORKLOAD,...]]. Needs scripts/server.sh start and bench/schema.sql loaded."""
import atexit, json, os, statistics as st, subprocess, sys, time
ROUNDS = int(sys.argv[1]) if len(sys.argv) > 1 else 10
CLIENTS = ["blood", "cpp", "chgo", "chgov2", "rust"]
WORK = sys.argv[2].split(",") if len(sys.argv) > 2 else ["ping", "ints", "strings", "nested", "mixed", "insert"]
SERVER, CLIENT, TAPE = "0-3,8-11", "4-7,12-15", "2-3"
for pid in subprocess.run(["pgrep", "-f", "clickhouse.*--config-file=config.xml"], capture_output=True, text=True).stdout.split():
    subprocess.run(["taskset", "-acp", SERVER, pid], capture_output=True)

STARTED = []
def spawn(argv): STARTED.append(subprocess.Popen(argv)); return STARTED[-1]
@atexit.register
def cleanup():
    for p in STARTED:
        if p.poll() is None: p.kill()
    for c in CLIENTS:
        if os.path.exists(f".tmp/bench-{c}.tape"): os.remove(f".tmp/bench-{c}.tape")
def swapped_in():
    return next(int(l.split()[1]) for l in open("/proc/vmstat") if l.startswith("pswpin ")) * 4 / 1024

def run(argv, want=None):
    p = subprocess.run(["taskset", "-c", CLIENT, "bin/launch"] + argv, capture_output=True)
    assert p.returncode == 0 and (want is None or p.stdout == want), (argv, p, want)
    wall, cpu, rss = map(float, p.stderr.split()[-3:])
    return p.stdout, {"wall": wall, "cpu": cpu, "rss_mb": rss / 1024}

def summary(rows): return {k: {"median": st.median(r[k] for r in rows), "min": min(r[k] for r in rows), "max": max(r[k] for r in rows)} for k in rows[0]}
port = lambda c: 18123 if c == "rust" else 19000
out = json.load(open("bench/results.json")) if len(sys.argv) > 2 and os.path.exists("bench/results.json") else {}
for w in WORK:
    for mode in ("plain", "lz4"):
        swap = swapped_in()
        got = {c: [] for c in CLIENTS}; want = None
        for i in range(ROUNDS + 1):
            for c in CLIENTS[i % 5:] + CLIENTS[:i % 5]:
                text, m = run([f"bin/bench-{c}", str(port(c)), mode, w], want); want = text
                if i: got[c].append(m)          # round 0 only warms up
        out[f"live/{w}/{mode}"] = {c: summary(v) for c, v in got.items()}
        if w == "ping":
            json.dump(out, open("bench/results.json", "w"), indent=1); print(w, mode, "done", flush=True)
            continue
        tapes, got = [], {c: [] for c in CLIENTS}
        for n, c in enumerate(CLIENTS):
            f = f".tmp/bench-{c}.tape"
            rec = spawn(["bin/tape", "record", str(19100 + n), str(port(c)), f]); time.sleep(0.3)
            run([f"bin/bench-{c}", str(19100 + n), mode, w], want); rec.wait()
            tapes.append(spawn(["taskset", "-c", TAPE, "bin/tape", "replay", str(19200 + n), f]))
        time.sleep(4)
        for i in range(ROUNDS + 1):
            for c in CLIENTS[i % 5:] + CLIENTS[:i % 5]:
                _, m = run([f"bin/bench-{c}", str(19200 + CLIENTS.index(c)), mode, w], want)
                if i: got[c].append(m)
        for t in tapes: t.kill(); t.wait()
        for c in CLIENTS: os.remove(f".tmp/bench-{c}.tape")
        out[f"replay/{w}/{mode}"] = {c: summary(v) for c, v in got.items()}
        json.dump(out, open("bench/results.json", "w"), indent=1); print(w, mode, f"done, {swapped_in() - swap:.0f} MB swapped in system-wide", flush=True)
