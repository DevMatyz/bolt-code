#!/usr/bin/env python3
"""Bolt vs C vs Rust benchmark runner.

Builds each benchmark in bench/bolt/*.bt (Bolt, default and --safe), bench/c/*.c (C, with the same C compiler
Bolt uses, at -O3 -march=native) and bench/rust/*.rs (rustc -C opt-level=3 -C target-cpu=native
-C codegen-units=1 -C panic=abort). It checks that all versions print the same output, then times them
*interleaved* (so background noise hits every contestant equally) and reports the best wall-clock time of
N rounds.

usage: python3 bench/run.py [rounds=7] [names...]
"""
import importlib.machinery
import importlib.util
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
BOLT = os.path.join(HERE, "..", "bin", "bolt")
OUT = os.path.join(HERE, "out")
RUSTFLAGS = ["-C", "opt-level=3", "-C", "target-cpu=native", "-C", "codegen-units=1", "-C", "panic=abort"]
# C gets Bolt's floating-point flags so both print the same digits (no FMA contraction, no errno from sqrt),
# but not -fwrapv: C keeps its undefined signed overflow, which gives its optimizer more freedom.
CFLAGS = ["-O3", "-march=native", "-fno-math-errno", "-ffp-contract=off", "-pthread"]


def c_compiler():
    """The C compiler Bolt itself would use (BOLT_CC, else the newest clang found, else gcc)."""
    loader = importlib.machinery.SourceFileLoader("bolt_cli", BOLT)
    spec = importlib.util.spec_from_loader("bolt_cli", loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod.find_cc(None)[0]


def ratio(other, bolt):
    r = other / bolt
    return f"{r:.2f}x faster" if r >= 1.0 else f"{1 / r:.2f}x slower"


def main():
    args = sys.argv[1:]
    rounds = int(args.pop(0)) if args and args[0].isdigit() else 7
    names = args or sorted(f[:-3] for f in os.listdir(os.path.join(HERE, "bolt")) if f.endswith(".bt"))
    os.makedirs(OUT, exist_ok=True)
    cc = c_compiler()
    print(f"C compiler: {' '.join(cc)}\n")
    print("| benchmark      | Bolt (s) | Bolt --safe (s) | C (s)  | Rust (s) | Bolt vs C     | Bolt vs Rust  | same output |")
    print("|----------------|----------|-----------------|--------|----------|---------------|---------------|-------------|")
    for name in names:
        exe = {k: os.path.join(OUT, f"{name}.{k}") for k in ("bolt", "safe", "c", "rust")}
        src = os.path.join(HERE, "bolt", name + ".bt")
        subprocess.run([BOLT, "build", src, "-o", exe["bolt"]], check=True)
        subprocess.run([BOLT, "build", src, "-o", exe["safe"], "--safe"], check=True)
        subprocess.run([*cc, *CFLAGS, os.path.join(HERE, "c", name + ".c"), "-o", exe["c"], "-lm"], check=True)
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
        print(f"| {name:<14} | {best['bolt']:8.3f} | {best['safe']:15.3f} | {best['c']:6.3f} | {best['rust']:8.3f} "
              f"| {ratio(best['c'], best['bolt']):<13} | {ratio(best['rust'], best['bolt']):<13} | {same:<11} |",
              flush=True)


if __name__ == "__main__":
    main()
