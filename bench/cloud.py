"""Runs every client against a remote server over TLS, in rotating order, and writes bench/cloud.json.
Usage: python3 bench/cloud.py setup | run [ROUNDS] | drop. Needs CH_HOST, CH_PORT, CH_USER, CH_PASSWORD
and CH_DATABASE set. Stops once this machine has received CAP_GB, since providers bill for traffic out."""
import json, os, re, statistics as st, subprocess, sys
E = os.environ; DB = E["CH_DATABASE"]; assert DB != "bench"
CAP_GB = float(E.get("CAP_GB", "35"))
E.update(BENCH_ROWS="2000000", BENCH_PINGS="50")
ROWS = {"100000000": "5000000", "20000000": "2000000", "5000000": "500000"}
CLIENTS = ["blood", "cpp", "chgo", "chgov2", "rust"]
# LZ4 is what anyone would use over the internet. One uncompressed run shows the cost of encryption.
WORK = [("ping", "lz4"), ("ints", "lz4"), ("strings", "lz4"), ("nested", "lz4"), ("mixed", "lz4"), ("mixed", "plain"), ("insert", "lz4")]

def sql(q):
    env = {**E, "CLICKHOUSE_USER": E["CH_USER"], "CLICKHOUSE_PASSWORD": E["CH_PASSWORD"]}
    subprocess.run(["clickhouse", "client", "--host", E["CH_HOST"], "--port", E["CH_PORT"], "--secure", "-q", q], env=env, check=True)

def received_gb():
    lines = [l.split(":") for l in open("/proc/net/dev") if ":" in l]
    return sum(int(v.split()[0]) for n, v in lines if n.strip().startswith(("en", "eth", "wl"))) / 1e9

def run(c, mode, w, want):
    port = E.get("CH_HTTP_PORT", "8443") if c == "rust" else E["CH_PORT"]
    p = subprocess.run(["timeout", "300", "bin/launch", f"bin/cloud-{c}", port, mode, w], capture_output=True)
    assert p.returncode == 0 and (want is None or p.stdout == want), (c, mode, w, p.stdout, want, p.stderr[-500:])
    wall, cpu, rss = map(float, p.stderr.split()[-3:])
    return p.stdout, {"wall": wall, "cpu": cpu, "rss_mb": rss / 1024}

def summary(rows): return {k: {"median": st.median(r[k] for r in rows), "min": min(r[k] for r in rows), "max": max(r[k] for r in rows)} for k in rows[0]}

if sys.argv[1] == "setup":
    text = re.split(r";\s*\n", open("bench/schema.sql").read())
    for q in (q.strip() for q in text):
        if "CREATE TABLE" not in q or "bench.check" in q: continue
        q = re.sub(r"numbers\((\d+)\)", lambda m: f"numbers({ROWS[m[1]]})", q)
        sql(q.replace("bench.", DB + "."))
elif sys.argv[1] == "drop":
    for t in ("ints", "strings", "nested", "mixed", "sink"): sql(f"DROP TABLE IF EXISTS {DB}.{t}")
else:
    rounds, start, out = int(sys.argv[2]) if len(sys.argv) > 2 else 10, received_gb(), {}
    for w, mode in WORK:
        got, want, before = {c: [] for c in CLIENTS}, None, received_gb()
        for i in range(rounds + 1):
            for c in CLIENTS[i % 5:] + CLIENTS[:i % 5]:
                if received_gb() - start > CAP_GB: sys.exit(f"stopped: over {CAP_GB} GB received")
                want, m = run(c, mode, w, want)
                if i: got[c].append(m)          # round 0 only warms up
        out[f"cloud/{w}/{mode}"] = {c: summary(v) for c, v in got.items()}
        json.dump(out, open("bench/cloud.json", "w"), indent=1)
        print(w, mode, f"done, {received_gb() - before:.2f} GB received", flush=True)
