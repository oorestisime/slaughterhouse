"""Prints bench/results.json as Markdown."""
import json
R = json.load(open("bench/results.json")); C = ["blood", "cpp", "chgo", "chgov2", "rust"]
N = ["Slaughterhouse", "clickhouse-cpp", "ch-go", "clickhouse-go", "Rust crate (HTTP)"]
for key, unit, scale in (("wall", "Elapsed seconds", 1), ("cpu", "Client CPU seconds", 1), ("rss_mb", "Peak memory, MB", 1)):
    for kind in ("live", "replay"):
        print(f"\n### {unit}, {kind} (median)\n\n| Workload | " + " | ".join(N) + " |\n|---|" + "---:|" * 5)
        for k, v in R.items():
            if k.startswith(kind): print(f"| {k.split('/',1)[1]} | " + " | ".join(f"{v[c][key]['median']*scale:.{0 if key=='rss_mb' else 3}f}" for c in C) + " |")
print("\n### Spread: (max - min) / median of elapsed time\n\n| Run | " + " | ".join(N) + " |\n|---|" + "---:|" * 5)
for k, v in R.items(): print(f"| {k} | " + " | ".join(f"{(v[c]['wall']['max']-v[c]['wall']['min'])/v[c]['wall']['median']*100:.0f}%" for c in C) + " |")
