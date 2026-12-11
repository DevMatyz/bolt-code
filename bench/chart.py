#!/usr/bin/env python3
"""Draws the README's benchmark chart: assets/bench-light.svg and assets/bench-dark.svg.

For every benchmark it shows how much faster Bolt is than C and than Rust (their time divided by Bolt's), on a
log scale so 1.3x and 30x both stay readable. The numbers are the ones in bench/results.md (best of 10 runs of
bench/run.py). After a new benchmark run, update RESULTS and run:  python3 bench/chart.py
"""
import math
import os

# (benchmark, Bolt seconds, C seconds, Rust seconds); a group starts with a ("#", title) row.
RESULTS = [
    ("#", "Single-threaded"),
    ("fib*", 0.015, 0.517, 0.584),
    ("sort (1 thread)", 0.453, 2.961, 0.505),
    ("mandelbrot", 0.293, 1.522, 1.492),
    ("matmul", 0.094, 0.277, 0.286),
    ("sieve", 0.381, 0.618, 0.551),
    ("hashmap", 0.477, 0.689, 0.856),
    ("strings", 0.362, 0.510, 0.467),
    ("nbody", 1.549, 2.102, 1.514),
    ("#", "Multi-threaded (par for, 4 cores)"),
    ("sort (all cores)", 0.244, 2.969, 0.491),
    ("mandelbrot_par", 0.076, 0.381, 0.383),
    ("matmul_par", 0.060, 0.118, 0.119),
    ("collatz_par", 0.256, 0.411, 0.414),
]
FOOTNOTE = ("* fib: Bolt inlines the recursion into itself and LLVM then merges the repeated calls, "
            "so it makes far fewer calls. Each call is not faster.")
NOISE = 0.05          # differences under 5% are noise on the test machine: labelled "tie"

THEMES = {   # surfaces are GitHub's; series colours are categorical slots 1 and 2, stepped per mode
    "light": dict(surface="#ffffff", border="#d0d7de", text="#191919", muted="#666666",
                  grid="#e7e7e7", axis="#c2c2c2", c="#257de0", rust="#f47230"),
    "dark": dict(surface="#0d1117", border="#30363d", text="#efefef", muted="#9c9c9c",
                 grid="#303030", axis="#474747", c="#338ced", rust="#e76624"),
}
SERIES = (("c", "vs C (clang 22, -O3 -march=native)"), ("rust", "vs Rust (opt-level=3, target-cpu=native)"))
FONT = "-apple-system, BlinkMacSystemFont, 'Segoe UI', system-ui, Helvetica, Arial, sans-serif"

W = 800
X0 = 200              # left edge of the plot
PW = 520              # plot width; the 80px to its right hold the value labels
BAR, GAP = 12, 2      # each benchmark gets two bars, 2px apart
ROW = 2 * BAR + GAP + 12
TOP = 112             # first group heading
GROUP = 30            # height of a group heading


def ratios():
    for r in RESULTS:
        if r[0] != "#":
            yield r[0], r[2] / r[1], r[3] / r[1]


ALL = [v for _, c, rs in ratios() for v in (c, rs)]
LO = 1.0 if min(ALL) >= 1 - NOISE else min(ALL) / 1.15          # axis starts at 1x unless Bolt loses somewhere
HI = max(ALL) * 1.3                                              # room for the last bar's label


def x(v):
    return X0 + math.log(max(v, LO) / LO) / math.log(HI / LO) * PW


def bar_path(x0, x1, y, h):
    """Square at the 1x baseline, 4px rounded at the data end (which may be on either side)."""
    w = abs(x1 - x0)
    r = min(4, w / 2, h / 2)
    d = 1 if x1 >= x0 else -1
    sweep = 1 if d > 0 else 0
    return (f"M{x0:.2f},{y} h{d * (w - r):.2f} a{r:.2f},{r:.2f} 0 0 {sweep} {d * r:.2f},{r:.2f} v{h - 2 * r:.2f} "
            f"a{r:.2f},{r:.2f} 0 0 {sweep} {-d * r:.2f},{r:.2f} h{-d * (w - r):.2f} z")


def fmt(v):
    return f"{v:.1f}×" if v >= 10 else f"{v:.2f}×"


def draw(t):
    rows, groups, y = [], [], TOP
    for item in RESULTS:
        if item[0] == "#":
            rows.append(("group", item[1], y))
            y += GROUP
            groups.append([y - 4, y])          # vertical extent of this group's bars
        else:
            rows.append(("bar", item, y))
            y += ROW
            groups[-1][1] = y - 8
    plot_bottom = groups[-1][1]
    h = plot_bottom + 74

    o = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{h}" viewBox="0 0 {W} {h}" '
         f'role="img" aria-labelledby="t d" font-family="{FONT}">']
    desc = "; ".join(f"{n.rstrip('*')}: {c:.2f}x faster than C, {r:.2f}x faster than Rust" for n, c, r in ratios())
    o.append('<title id="t">How much faster Bolt is than C and Rust</title>')
    o.append(f'<desc id="d">Their time divided by Bolt time, per benchmark. {desc}.</desc>')
    o.append(f'<rect x="0.5" y="0.5" width="{W - 1}" height="{h - 1}" rx="12" fill="{t["surface"]}" '
             f'stroke="{t["border"]}"/>')
    o.append(f'<text x="28" y="40" font-size="20" font-weight="600" fill="{t["text"]}">'
             'How much faster Bolt is than C and Rust</text>')
    o.append(f'<text x="28" y="64" font-size="13" fill="{t["muted"]}">Their time ÷ Bolt’s time for the same '
             'program with identical output, best of 10 runs. Log scale; higher is better.</text>')
    lx = 28
    for key, label in SERIES:
        o.append(f'<rect x="{lx}" y="80" width="12" height="12" rx="3" fill="{t[key]}"/>')
        o.append(f'<text x="{lx + 18}" y="90.5" font-size="13" fill="{t["text"]}">{label}</text>')
        lx += 18 + len(label) * 6.9 + 26

    # grid and ticks per group, so the group headings sit on clear space; 1x is the "same speed" line
    ticks = [2 ** k for k in range(math.ceil(math.log2(LO)), math.floor(math.log2(HI)) + 1)]
    for gy0, gy1 in groups:
        for v in ticks:
            if v != 1:
                o.append(f'<line x1="{x(v):.2f}" y1="{gy0}" x2="{x(v):.2f}" y2="{gy1}" stroke="{t["grid"]}"/>')
        o.append(f'<line x1="{x(1):.2f}" y1="{gy0}" x2="{x(1):.2f}" y2="{gy1}" stroke="{t["axis"]}"/>')
    for v in ticks:
        o.append(f'<text x="{x(v):.2f}" y="{plot_bottom + 20}" font-size="12" text-anchor="middle" '
                 f'fill="{t["muted"]}" style="font-variant-numeric: tabular-nums">{v:g}×</text>')
    o.append(f'<text x="28" y="{plot_bottom + 50}" font-size="12" fill="{t["muted"]}">{FOOTNOTE}</text>')

    for kind, item, ry in rows:
        if kind == "group":
            o.append(f'<text x="28" y="{ry + 19}" font-size="13" font-weight="600" fill="{t["text"]}">'
                     f'{item}</text>')
            continue
        name, bolt = item[0], item[1]
        o.append(f'<text x="{X0 - 12}" y="{ry + BAR + GAP / 2 + 4.5}" font-size="13" text-anchor="end" '
                 f'fill="{t["text"]}">{name}</text>')
        for i, (key, _) in enumerate(SERIES):
            s = item[2 + i] / bolt
            by = ry + i * (BAR + GAP)
            ty = by + BAR / 2 + 4
            if abs(s - 1) < NOISE:
                o.append(f'<rect x="{x(1) - 1:.2f}" y="{by}" width="3" height="{BAR}" rx="1" fill="{t[key]}"/>')
                o.append(f'<text x="{x(1) + 8:.2f}" y="{ty}" font-size="12" fill="{t["muted"]}">'
                         f'tie ({fmt(s)})</text>')
                continue
            o.append(f'<path d="{bar_path(x(1), x(s), by, BAR)}" fill="{t[key]}"/>')
            tx, anchor = (x(s) + 6, "start") if s >= 1 else (x(s) - 6, "end")
            o.append(f'<text x="{tx:.2f}" y="{ty}" font-size="12" font-weight="600" text-anchor="{anchor}" '
                     f'fill="{t["text"]}" style="font-variant-numeric: tabular-nums">{fmt(s)}</text>')
    o.append("</svg>")
    return "\n".join(o) + "\n"


def main():
    out = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "assets")
    os.makedirs(out, exist_ok=True)
    for name, theme in THEMES.items():
        path = os.path.join(out, f"bench-{name}.svg")
        with open(path, "w") as f:
            f.write(draw(theme))
        print("wrote", os.path.normpath(path))


if __name__ == "__main__":
    main()
