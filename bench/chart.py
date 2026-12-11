#!/usr/bin/env python3
"""Draws the README's Bolt-vs-Rust chart: assets/bench-light.svg and assets/bench-dark.svg.

The numbers are the ones in bench/results.md (best of 10 runs of bench/run.py). After a new benchmark run,
update RESULTS and run:  python3 bench/chart.py
"""
import os

# (benchmark, Bolt seconds, Rust seconds); a group starts with a ("#", title) row.
RESULTS = [
    ("#", "Single-threaded"),
    ("mandelbrot", 0.298, 1.491),
    ("matmul", 0.109, 0.324),
    ("sieve", 0.381, 0.627),
    ("strings", 0.306, 0.452),
    ("hashmap", 0.722, 0.938),
    ("fib", 0.518, 0.572),
    ("sort (1 thread)", 0.470, 0.509),
    ("nbody", 1.549, 1.520),
    ("#", "Multi-threaded (par for, 4 cores)"),
    ("mandelbrot_par", 0.076, 0.382),
    ("matmul_par", 0.064, 0.138),
    ("sort (all cores)", 0.250, 0.516),
    ("collatz_par", 0.421, 0.416),
]
NOISE = 0.05          # differences under 5% are noise on the test machine: labelled "tie"

THEMES = {
    "light": dict(surface="#ffffff", border="#d0d7de", text="#191919", muted="#666666",
                  grid="#e7e7e7", axis="#c2c2c2", bar="#257de0"),
    "dark": dict(surface="#0d1117", border="#30363d", text="#efefef", muted="#9c9c9c",
                 grid="#303030", axis="#474747", bar="#338ced"),
}
FONT = "-apple-system, BlinkMacSystemFont, 'Segoe UI', system-ui, Helvetica, Arial, sans-serif"

W = 800
X0 = 200              # plot baseline (0x)
PW = 520              # plot width
XMAX = 5.5            # axis maximum
ROW, BAR = 28, 16
TOP = 80              # first group heading
GROUP = 30            # height of a group heading


def x(v):
    return X0 + v / XMAX * PW


def bar_path(x1, y, h):
    """Square at the baseline, 4px rounded at the data end."""
    w = x1 - X0
    r = min(4, w / 2, h / 2)
    return (f"M{X0},{y} h{w - r:.2f} a{r},{r} 0 0 1 {r},{r} v{h - 2 * r} "
            f"a{r},{r} 0 0 1 {-r},{r} h{-(w - r):.2f} z")


def draw(t):
    rows, groups, y = [], [], TOP
    for item in RESULTS:
        if item[0] == "#":
            rows.append(("group", item[1], y))
            y += GROUP
            groups.append([y - 2, y])          # vertical extent of this group's bars
        else:
            rows.append(("bar", item, y))
            y += ROW
            groups[-1][1] = y + 2
    plot_bottom = y + 2
    h = plot_bottom + 46

    o = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{h}" viewBox="0 0 {W} {h}" '
         f'role="img" aria-labelledby="t d" font-family="{FONT}">']
    speedups = ", ".join(f"{n} {rust / bolt:.2f}x" for n, bolt, rust in
                         (r for r in RESULTS if r[0] != "#"))
    o.append('<title id="t">How much faster Bolt is than Rust</title>')
    o.append(f'<desc id="d">Rust time divided by Bolt time, per benchmark: {speedups}.</desc>')
    o.append(f'<rect x="0.5" y="0.5" width="{W - 1}" height="{h - 1}" rx="12" fill="{t["surface"]}" '
             f'stroke="{t["border"]}"/>')
    o.append(f'<text x="28" y="40" font-size="20" font-weight="600" fill="{t["text"]}">'
             'How much faster Bolt is than Rust</text>')
    o.append(f'<text x="28" y="64" font-size="13" fill="{t["muted"]}">Rust’s time ÷ Bolt’s time for the '
             'same program with identical output, best of 10 runs. Higher is better.</text>')

    # grid, axis ticks and the Rust reference line, drawn per group so the group headings sit on clear space
    for gy0, gy1 in groups:
        for v in range(0, 6):
            if v != 1:
                o.append(f'<line x1="{x(v)}" y1="{gy0}" x2="{x(v)}" y2="{gy1}" '
                         f'stroke="{t["axis"] if v == 0 else t["grid"]}"/>')
        o.append(f'<line x1="{x(1)}" y1="{gy0}" x2="{x(1)}" y2="{gy1}" stroke="{t["muted"]}" '
                 f'stroke-width="1.5" stroke-dasharray="6 4"/>')
    for v in range(0, 6):
        o.append(f'<text x="{x(v)}" y="{plot_bottom + 20}" font-size="12" text-anchor="middle" '
                 f'fill="{t["muted"]}" style="font-variant-numeric: tabular-nums">{v}×</text>')
    o.append(f'<text x="{x(1) + 6}" y="{TOP + 19}" font-size="12" fill="{t["muted"]}">Rust = 1×</text>')

    for kind, item, ry in rows:
        if kind == "group":
            o.append(f'<text x="28" y="{ry + 19}" font-size="13" font-weight="600" fill="{t["text"]}">'
                     f'{item}</text>')
            continue
        name, bolt, rust = item
        s = rust / bolt
        by = ry + (ROW - BAR) / 2
        tie = abs(s - 1) < NOISE
        label = f'{name}<tspan fill="{t["muted"]}"> (tie)</tspan>' if tie else name
        o.append(f'<text x="{X0 - 12}" y="{ry + ROW / 2 + 4.5}" font-size="13" text-anchor="end" '
                 f'fill="{t["text"]}">{label}</text>')
        o.append(f'<path d="{bar_path(x(s), by, BAR)}" fill="{t["bar"]}"/>')
        o.append(f'<text x="{x(s) + 8}" y="{ry + ROW / 2 + 4.5}" font-size="13" font-weight="600" '
                 f'fill="{t["text"]}">{s:.2f}×</text>')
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
