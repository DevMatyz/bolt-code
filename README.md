<p align="center">
  <img src="assets/logo.png" alt="Bolt" width="180">
</p>

<p align="center">
  <b>A small, fast, compiled programming language that reads like a mix of Rust, Go and Python.</b><br>
  Bolt compiles through optimized C to native machine code: no runtime, no garbage collector, no VM.
</p>

<p align="center">
  <img alt="version 1.2.0" src="https://img.shields.io/badge/version-1.2.0-111111?style=flat-square">
  <img alt="Linux and macOS" src="https://img.shields.io/badge/platform-Linux%20%7C%20macOS-111111?style=flat-square">
  <img alt="needs Python 3.8+ and clang or gcc" src="https://img.shields.io/badge/needs-Python%203.8%2B%20%C2%B7%20clang%20or%20gcc-111111?style=flat-square">
</p>

<p align="center">
  <a href="#install">Install</a> ·
  <a href="docs/guide.md">Language guide</a> ·
  <a href="docs/reference.md">Standard library</a> ·
  <a href="docs/cli.md">CLI</a> ·
  <a href="docs/performance.md">Performance</a> ·
  <a href="examples">Examples</a>
</p>

```rust
struct Point { x: f64, y: f64 }

fn dist(p: Point) -> f64 {
    return sqrt(p.x * p.x + p.y * p.y)
}

fn main() {
    var counts: {str: i64} = {}
    for w in split("the cat and the hat", " ") { counts[w] += 1 }
    println(counts["the"])                       // 2

    let p = Point { x: 3.0, y: 4.0 }
    println(p, " is ", p.dist(), " from origin") // Point { x: 3.0, y: 4.0 } is 5.0 from origin

    var xs = [5, 3, 9, 1]
    sort(xs)
    println(xs)                                  // [1, 3, 5, 9]
}
```

## Why Bolt

- **Fast.** Faster than the same program in Rust in 10 of 12 benchmarks, tied in the other 2, with identical
  output. The compiler vectorizes loops LLVM can't, packs bool arrays into bits, and ships fast strings, hash maps
  and sorting.
- **Simple.** Type inference, structs, enums with `match`, f-strings, methods, modules. One file and one command
  to run it.
- **Every core with one keyword.** `par for` spreads a loop over all cores, turns `total += x` into a safe
  parallel sum, and rejects data races at compile time.
- **Safe when you want it.** `--safe` adds bounds and division checks, hoisted out of hot loops so they cost
  almost nothing.

## Faster than Rust

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="assets/bench-dark.svg">
  <img alt="Bar chart of how much faster Bolt is than Rust. Single-threaded: mandelbrot 5.00x, matmul 2.97x, sieve 1.65x, strings 1.48x, hashmap 1.30x, fib 1.10x, sort 1.08x, nbody 0.98x (tie). Multi-threaded: mandelbrot_par 5.03x, matmul_par 2.16x, sort on all cores 2.06x, collatz_par 0.99x (tie)." src="assets/bench-light.svg" width="100%">
</picture>

Same algorithm in both languages, identical output, best of 10 interleaved runs on a 4-core x86-64 VM, Rust at its
fastest settings (`opt-level=3`, `target-cpu=native`). Bolt wins mandelbrot and matmul because the compiler runs
loop iterations side by side in SIMD lanes and interleaves loop nests, which LLVM doesn't do for Rust; the sieve
because it stores `[bool]` arrays as bits. Hand-written SIMD or bitsets in Rust would close those gaps; the point is
that plain Bolt code gets there by itself. The [performance guide](docs/performance.md) explains every result.

<details>
<summary><b>Full results table</b></summary>

#### Single-threaded (Bolt vs Rust)

`sort (1 thread)` was run with `BOLT_THREADS=1`.

| benchmark | Bolt (s) | Bolt --safe (s) | Rust (s) | Bolt vs Rust | same output |
|---|---:|---:|---:|---|---|
| mandelbrot | 0.298 | 0.297 | 1.491 | **5.01x faster** ³ | yes |
| matmul | 0.109 | 0.104 | 0.324 | **2.97x faster** ³ | yes |
| sieve | 0.381 | 0.376 | 0.627 | **1.65x faster** ² | yes |
| strings | 0.306 | 0.312 | 0.452 | **1.48x faster** | yes |
| hashmap | 0.722 | 0.708 | 0.938 | **1.30x faster** | yes |
| fib | 0.518 | 0.515 | 0.572 | **1.10x faster** | yes |
| sort (1 thread) | 0.470 | 0.475 | 0.509 | **1.08x faster** | yes |
| nbody | 1.549 | 1.552 | 1.520 | tie (within noise) | yes |

#### Multi-threaded (Bolt `par for` vs Rust `std::thread::scope`)

| benchmark | Bolt (s) | Bolt --safe (s) | Rust (s) | Bolt vs Rust | same output |
|---|---:|---:|---:|---|---|
| mandelbrot_par | 0.076 | 0.076 | 0.382 | **5.04x faster** ³ | yes |
| matmul_par | 0.064 | 0.066 | 0.138 | **2.16x faster** ³ | yes |
| sort (automatic, all cores) | 0.250 | 0.247 | 0.516 | **2.07x faster** ¹ | yes |
| collatz_par | 0.421 | 0.422 | 0.416 | tie (within noise) | yes |

¹ Bolt's `sort()` goes parallel by itself on big arrays. Rust's standard library has no parallel sort (the `rayon` crate has one), so this compares against Rust's single-threaded `sort_unstable`.

² Bolt stores this `[bool]` array as bits, 8 per byte, because the compiler proved nothing can tell the difference (Bolt never hands out the address of an element). Rust's `Vec<bool>` must use a byte per element, so the 100 MB array is 12.5 MB in Bolt. Both programs are the same loop over a plain bool array; a hand-written Rust bitset would close the gap, but `vec![false; n]` cannot. The array is big enough that times depend on memory and page faults, which vary on a shared VM: across runs Bolt stayed at 0.38 s while Rust's best ranged from 0.63 s to 0.83 s (1.6x to 2.2x).

³ Bolt runs 16 mandelbrot points at once in SIMD lanes, and unroll-and-jams matmul's loop nest so each value loaded from memory is used several times ([how](docs/performance.md#mandelbrot-from-a-tie-to-5x-faster)). LLVM does neither by itself, so Rust's identical plain loops don't get them. The output stays bit-identical. Hand-written SIMD or hand-blocked loops in Rust would close the gap. matmul's times vary more between runs on this VM: across three runs Bolt was 3.0x to 3.5x faster single-threaded and 1.95x to 2.3x faster with `par for`.

Reproduce with `python3 bench/run.py` (sources in `bench/bolt/` and `bench/rust/`).

</details>

## Install

Requirements: **Python 3.8+** and **clang** (recommended) or **gcc**, on Linux or macOS (use WSL on Windows).
Bolt uses the newest clang it finds; `python3 -m pip install ziglang` provides a current one (clang 22) if
your system's is old ([details](docs/cli.md#choosing-the-c-backend)).

```sh
git clone https://github.com/DevMatyz/bolt-code.git
cd bolt-code
./install.sh                 # links `bolt` into ~/.local/bin
bolt run examples/hello.bt
```

Or run it in place without installing: `./bin/bolt run examples/hello.bt`.

## Quick tour

```sh
bolt run app.bt              # compile + run (cached, so re-runs start instantly)
bolt run --safe app.bt       # with bounds checks: use while developing
bolt test app.bt             # run the test_ functions in app.bt
bolt build app.bt -o app     # standalone native binary
bolt check app.bt            # type-check only
bolt emit-c app.bt           # see the generated C
```

A little more of the language:

```rust
enum Shape {
    Circle(f64),
    Rect(f64, f64),
}

fn area(s: Shape) -> f64 {
    return match s {
        Circle(r) => 3.14159 * r * r
        Rect(w, h) => w * h
    }
}

fn main() {
    for s in [Shape.Circle(1.0), Shape.Rect(2.0, 3.5)] {
        println(f"{s:<16} area {area(s):.2}")    // Circle(1.0)      area 3.14
    }

    // every core, one keyword: `hits += 1` becomes a parallel sum
    var hits = 0
    par for i in 0..10_000_000 {
        if i * i % 7 == 1 { hits += 1 }
    }
    println(f"{hits} hits")                        // 2857143 hits
}
```

## What's in the language

- **Types:** `i8`–`i64`, `u8`–`u64`, `f32`, `f64`, `bool`, `str`, arrays `[T]`, hash maps `{K: V}`, structs,
  enums with values (`enum Shape { Circle(f64), Rect(f64, f64) }`)
- **Pattern matching:** `match` on enums, numbers, ranges, chars and strings, with guards, checked for missing cases;
  `if` and `match` also work as expressions
- **f-strings:** `f"{name:<10} {price:>8.2} {mask:08b}"`, and `to_str` works on any value
- **Static type checking** with inference (`let x = 5`) and clear, pointed error messages
- **Control flow:** `if / else if / else`, `while`, `loop`, `for i in 0..n step k`, `for i, x in array`, `for k, v in map`, `par for`
- **Functions** with method-call syntax (`xs.push(1)`, `p.dist()`, `s.trim().upper()`)
- **Batteries:** strings (`split`, `join`, `find`, `substr`, `trim`, ...), math, file and stdin I/O, args,
  random numbers, timing, O(n) parallel radix `sort`, fast hash maps, arena-allocated strings
- **Modules** with `import "file"` and **C interop** with `extern fn`
- **Multi-core in one keyword:** `par for i in 0..n { ... }` with automatic reductions and compile-time data-race checks
- **Two build modes:** fastest by default, or `--safe` with bounds and division checks (hoisted out of loops, so nearly free)
- **Built-in testing:** `bolt test` runs every `test_` function, each isolated in its own process
- **Compile-time array lengths:** arrays made from literals that never change size get constant `len()`, fully
  unrolled loops, inlined helpers and stack storage, automatically
- **Packed bool arrays:** `[false; n]` is stored as bits when the compiler proves it's safe: 8x less memory
- **Automatic loop optimizations:** loops with a data-dependent `while` run 16 iterations at once in SIMD lanes,
  and matrix-style loop nests are unroll-and-jammed, both proven not to change the output

## Documentation

| Doc | What's in it |
|---|---|
| [Language guide](docs/guide.md) | The full language, start to finish |
| [Standard library reference](docs/reference.md) | Every built-in function |
| [CLI reference](docs/cli.md) | `bolt run / build / check / emit-c` and flags |
| [Performance & benchmarks](docs/performance.md) | Bolt vs Rust numbers, and why |
| [examples/](examples) | Runnable programs: calculator (enums, match, tests), fizzbuzz, word count, game of life, guessing game, parallel primes, modules, C interop |

## Project layout

```
bin/bolt              the command-line tool
compiler/boltc.py     the compiler: parser, type checker, optimizer, C generator (Python)
compiler/runtime.h    the runtime (strings arena, thread pool, I/O) included in every program
lib/                  standard library modules written in Bolt (import "strings")
examples/             example programs
tests/                regression tests: tests/run.sh
bench/                Bolt vs Rust benchmarks: python3 bench/run.py (chart: bench/chart.py)
assets/               logo and benchmark charts
docs/                 documentation
```

## Status & limitations

Bolt 1.2 is a complete, usable language for command-line tools, algorithms, simulations, data crunching and
competitive programming. Things it does **not** have yet: generics, closures, general-purpose threads
(`par for` covers data parallelism), and a package manager. Memory is freed at exit or with `free()`; there is no GC
(see [Memory model](docs/guide.md#20-memory-model)).
