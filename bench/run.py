#!/usr/bin/env python3
"""Bolt vs Rust benchmark runner.

Builds each benchmark in bench/bolt/*.bt (Bolt, default and --safe) and bench/rust/*.rs
(rustc -C opt-level=3 -C target-cpu=native -C codegen-units=1 -C panic=abort), checks that
all versions print the same output, then times them *interleaved* (so background noise hits
every contestant equally) and reports the best wall-clock time of N rounds.

usage: python3 bench/run.py [rounds=7] [names...]
"""
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
BOLT = os.path.join(HERE, "..", "bin", "bolt")
OUT = os.path.join(HERE, "out")
RUSTFLAGS = ["-C", "opt-level=3", "-C", "target-cpu=native", "-C", "codegen-units=1", "-C", "panic=abort"]


def main():
    args = sys.argv[1:]
    rounds = int(args.pop(0)) if args and args[0].isdigit() else 7
    names = args or sorted(f[:-3] for f in os.listdir(os.path.join(HERE, "bolt")) if f.endswith(".bt"))
    os.makedirs(OUT, exist_ok=True)
    print(f"| benchmark  | Bolt (s) | Bolt --safe (s) | Rust (s) | Bolt vs Rust  | same output |")
    print(f"|------------|----------|-----------------|----------|---------------|-------------|")
    for name in names:
        exe = {k: os.path.join(OUT, f"{name}.{k}") for k in ("bolt", "safe", "rust")}
        src = os.path.join(HERE, "bolt", name + ".bt")
        subprocess.run([BOLT, "build", src, "-o", exe["bolt"]], check=True)
        subprocess.run([BOLT, "build", src, "-o", exe["safe"], "--safe"], check=True)
        subprocess.run(["rustc", *RUSTFLAGS, os.path.join(HERE, "rust", name + ".rs"), "-o", exe["rust"]],
                       check=True, stderr=subprocess.DEVNULL)
        outs = {k: subprocess.run([e], capture_output=True, text=True).stdout for k, e in exe.items()}
        same = "yes" if len(set(outs.values())) == 1 else "NO"
        best = {k: float("inf") for k in exe}
        for _ in range(rounds):
            for k, e in exe.items():
                t = time.perf_counter()
                subprocess.run([e], stdout=subprocess.DEVNULL)
                best[k] = min(best[k], time.perf_counter() - t)
        r = best["rust"] / best["bolt"]
        rel = f"{r:.2f}x faster" if r >= 1.0 else f"{1 / r:.2f}x slower"
        print(f"| {name:<10} | {best['bolt']:8.3f} | {best['safe']:15.3f} | {best['rust']:8.3f} | {rel:<13} | {same:<11} |",
              flush=True)


if __name__ == "__main__":
    main()
