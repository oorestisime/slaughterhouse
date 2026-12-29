"""Feeds the client damaged server responses. Every run must end quickly, in rows or a clean error. Half of them read
the rows as they are, and half as text."""
import collections, subprocess, sys
from concurrent.futures import ThreadPoolExecutor
runs, seed = int(sys.argv[1]), sys.argv[2]
Q = ("SELECT number a, toString(number) b, if(number%3=0,NULL,number) c, range(number%5) d, "
     "toLowCardinality(toString(number%9)) e, (number, map('k', number)) f, toFixedString('abc', 5) g, "
     "arrayMap(x->toLowCardinality(toString(x)), range(number%4)) h, "
     "multiIf(number%3=0,number::Variant(UInt64,String,Array(UInt64)),number%3=1,toString(number)::Variant(UInt64,String,Array(UInt64)),NULL) i, "
     "multiIf(number%3=0,number::Dynamic,number%3=1,[toString(number)::Dynamic]::Dynamic,NULL) j, "
     "toDecimal64(number, 5) k, CAST(number%2, 'Enum8(\\'a\\' = 0, \\'b\\' = 1)') l, toDateTime64(number, 3, 'Europe/Athens') m "
     "FROM numbers(300) SETTINGS max_block_size = 100")
bad = 0
for mode in ("plain", "lz4", "zstd"):
    tape = f".tmp/fuzz-{mode}.tape"
    rec = subprocess.Popen(["bin/tape", "record", "19010", "19000", tape]); subprocess.run(["sleep", "0.3"])
    subprocess.run(["bin/dev", "rows", "19010", mode, Q], capture_output=True); rec.wait()
    # Undamaged, both ways send the same bytes and so can use the same tape.
    srv = subprocess.Popen(["bin/tape", "replay", "19012", tape]); subprocess.run(["sleep", "0.3"])
    want = {how: subprocess.run(["bin/dev", how, "19012", mode, Q], capture_output=True) for how in ("rows", "text")}; srv.kill()
    for w in want.values(): assert w.returncode == 0 and w.stdout, w.stderr
    srv = subprocess.Popen(["bin/tape", "fuzz", "19011", tape, seed]); subprocess.run(["sleep", "0.3"])
    def one(i):
        how = ("rows", "text")[i % 2]
        try: r = subprocess.run(["bin/dev", how, "19011", mode, Q], capture_output=True, timeout=10)
        except subprocess.TimeoutExpired: return "TIMEOUT", ""
        if r.returncode == 0: return ("same rows" if r.stdout == want[how].stdout else "different rows"), ""
        text = r.stderr.decode(errors="replace")
        return (text.split("{")[0].strip() if r.returncode == 1 and text.startswith("Error.") else f"CRASH {r.returncode}"), text
    with ThreadPoolExecutor(12) as pool: got = list(pool.map(one, range(runs)))
    srv.kill(); print(mode, dict(collections.Counter(k for k, _ in got)))
    worst = [(k, t) for k, t in got if k.startswith(("CRASH", "TIMEOUT"))]; bad += len(worst)
    for k, t in worst[:4]: print(k, t[:900])
sys.exit(bad > 0)
