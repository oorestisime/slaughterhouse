"""Draws docs/bench.svg from bench/results.json. Every panel has its own scale."""
import json
R = json.load(open("bench/results.json"))
C = [("blood", "Slaughterhouse"), ("cpp", "clickhouse-cpp"), ("chgo", "ch-go"), ("chgov2", "clickhouse-go"), ("rust", "Rust crate*")]
P = [("mixed", "20-column table, 5M rows"), ("strings", "Text, 20M rows"), ("nested", "Nullable, dictionary, array, 20M rows"),
     ("ints", "Integers, 100M rows"), ("insert", "Insert, 10M rows"), ("ping", "5,000 small queries")]
W, H, LABEL, BAR = 430, 168, 112, 250
out = []
for i, (key, title) in enumerate(P):
    x, y = 10 + i % 2 * (W + 20), 24 + i // 2 * H
    v = {c: R[f"live/{key}/lz4"][c]["wall"]["median"] for c, _ in C}
    out.append(f'<text x="{x}" y="{y}" font-weight="600" font-size="14">{title}</text>')
    for n, (c, name) in enumerate(C):
        t, w = y + 14 + n * 23, max(2, BAR * v[c] / max(v.values()))
        ours = c == "blood"
        out.append(f'<text x="{x + LABEL - 8}" y="{t + 12}" text-anchor="end"{" font-weight=\"600\"" if ours else ""}>{name}</text>'
                   f'<rect x="{x + LABEL}" y="{t}" width="{w:.1f}" height="16" rx="3" fill="{"#dc1f3a" if ours else "#8b949e"}"{"" if ours else " fill-opacity=\".55\""}/>'
                   f'<text x="{x + LABEL + w + 7:.1f}" y="{t + 12}"{" font-weight=\"600\"" if ours else ""}>{v[c]:.2f} s</text>')
# Mid-grey text reads on GitHub's light and dark backgrounds.
open("docs/bench.svg", "w").write(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {2 * W + 40} {3 * H + 4}" font-family="-apple-system,Segoe UI,Helvetica,Arial,sans-serif" font-size="12" fill="#7d8590"><title>Elapsed seconds per client, lower is better</title>\n' + "\n".join(out) + "\n</svg>\n")
