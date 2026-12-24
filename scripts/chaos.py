"""Pushes rows through a batcher while connections are cut and the server is killed, then counts them.
Usage: chaos.py ROWS SEED. Needs the test server and scripts/build.sh."""
import os, random, signal, socket, subprocess, sys, threading, time
rows, seed = int(sys.argv[1]), sys.argv[2]
rnd, cuts, live, stop = random.Random(seed), {"any": 0, "before the answer": 0}, True, False
# How long things break. load.blood has 60 seconds after its last row, and it needs some of them in peace: rows
# that a server never lets it store are lost, and rightly so.
TROUBLE = 30
first = threading.Event()   # set when the loader has connected

def pump(a, b, answers):
    """Copies a to b. Now and then drops the connection, or only what the server answered."""
    try:
        while data := a.recv(65536):
            if live and answers and len(data) < 200 and rnd.random() < .10:
                cuts["before the answer"] += 1; break   # The server is done and we never hear of it.
            if live and rnd.random() < .004: cuts["any"] += 1; break
            b.sendall(data)
    except OSError: pass
    for s in (a, b):
        try: s.shutdown(socket.SHUT_RDWR)
        except OSError: pass

def proxy():
    door = socket.create_server(("127.0.0.1", 19020))
    while True:
        a, _ = door.accept(); first.set()
        try: b = socket.create_connection(("127.0.0.1", 19000), 2); b.settimeout(None)
        except OSError: a.close(); continue
        for args in ((a, b, False), (b, a, True)): threading.Thread(target=pump, args=args, daemon=True).start()

def sql(q): return subprocess.run(["clickhouse", "client", "--port", "19000", "-q", q], capture_output=True, text=True, check=True).stdout.strip()

def killer():
    global live
    end = time.time() + TROUBLE
    while not stop:
        time.sleep(rnd.uniform(3, 4.5))
        if stop: return
        if time.time() > end: live = False; return
        os.kill(int(open(".tmp/ch/pid").read()), signal.SIGKILL); time.sleep(rnd.uniform(.5, 2))
        subprocess.run(["scripts/server.sh", "start"], check=True); kills.append(1)

threading.Thread(target=proxy, daemon=True).start()
bad = 0
for name, window in (("chaos_dedup", 10000), ("chaos_plain", 0)):
    kills, stop, live = [], False, False
    sql(f"CREATE OR REPLACE TABLE {name} (id UInt64, body String) ENGINE = MergeTree ORDER BY id SETTINGS non_replicated_deduplication_window = {window}")
    cuts.update({k: 0 for k in cuts})
    # Cuts begin a moment after the loader first connects, not after it starts: a binary that macOS has
    # not seen before can take that long to start.
    first.clear(); load = subprocess.Popen(["bin/load", "19020", name, str(rows)]); first.wait(30); time.sleep(.3); live = True
    k = threading.Thread(target=killer); k.start()
    code = load.wait(); stop = True; k.join(); live = False
    total, unique, right = map(int, sql(f"SELECT count(), uniqExact(id), countIf(body = concat('row ', toString(intDiv(id, 8)))) FROM {name}").split())
    print(f"{name}: {rows} pushed, {rows - unique} missing, {total - unique} twice; {len(kills)} server kills, cuts {cuts}", flush=True)
    bad += code != 0 or unique != rows or right != total or (window > 0 and total != unique)
    if not kills or not sum(cuts.values()): bad += 1; print("nothing broke, so this showed nothing", flush=True)
    sql(f"DROP TABLE {name}")
sys.exit(bad > 0)
