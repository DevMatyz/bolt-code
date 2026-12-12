<p align="center">
  <img src="assets/logo.png" alt="Bolt" width="180">
</p>

<p align="center">
  <b>A small, fast, compiled programming language that reads like a mix of Rust, Go and Python.</b><br>
  Bolt compiles through optimized C to native machine code: a tiny runtime with a garbage collector and threads, no VM.
</p>

<p align="center">
  <img alt="version 1.6.0" src="https://img.shields.io/badge/version-1.6.0-111111?style=flat-square">
  <a href="LICENSE"><img alt="MIT license" src="https://img.shields.io/badge/license-MIT-111111?style=flat-square"></a>
  <img alt="Linux, macOS and Windows" src="https://img.shields.io/badge/platform-Linux%20%7C%20macOS%20%7C%20Windows-111111?style=flat-square">
  <a href="https://github.com/DevMatyz/bolt-code/actions/workflows/ci.yml"><img alt="CI" src="https://img.shields.io/github/actions/workflow/status/DevMatyz/bolt-code/ci.yml?branch=main&style=flat-square&label=tests"></a>
  <img alt="needs Python 3.8+ and clang or gcc" src="https://img.shields.io/badge/needs-Python%203.8%2B%20%C2%B7%20clang%20or%20gcc-111111?style=flat-square">
</p>

<p align="center">
  <a href="#install">Install</a> ·
  <a href="docs/tour.md"><b>10-minute tour</b></a> ·
  <a href="docs/guide.md">Language guide</a> ·
  <a href="docs/reference.md">Standard library</a> ·
  <a href="docs/apps.md">Building apps</a> ·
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

- **Fast.** Faster than the same plain program in C in all 12 benchmarks, and faster than Rust in 11 (nbody is a
  tie), with identical output. The compiler runs loop iterations side by side in SIMD lanes, interleaves loop nests,
  packs bool arrays into bits and inlines recursion into itself, which clang and rustc don't do. It also ships a
  radix sort, SwissTable-style hash maps and arena strings.
- **Simple.** Type inference, structs, enums with `match`, f-strings, methods, modules. One file and one command
  to run it.
- **Every core with one keyword.** `par for` spreads a loop over all cores, turns `total += x` into a safe
  parallel sum, and rejects data races at compile time.
- **Safe when you want it.** `--safe` adds bounds and division checks, hoisted out of hot loops so they cost
  almost nothing.
- **Runs everywhere.** Linux, macOS and Windows, tested on all three in CI. `bolt build` makes a standalone
  native program.
- **Ready for real programs.** TCP, TLS and WebSockets, an HTTP client and server toolkit, JSON, environment variables and
  shell commands are built in or one `import` away. See the web server and the real-time Discord bot below.

## Faster than C and Rust

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="assets/bench-dark.svg">
  <img alt="Bar chart, log scale, of how much faster Bolt is than C and than Rust. Single-threaded: fib 34.5x faster than C and 38.9x faster than Rust (fewer calls, see note); sort 6.54x and 1.11x; mandelbrot 5.19x and 5.09x; matmul 2.95x and 3.04x; sieve 1.62x and 1.45x; hashmap 1.44x and 1.79x; strings 1.50x and 1.46x; nbody 1.36x and a tie. Multi-threaded: sort on all cores 12.2x and 2.01x; mandelbrot_par 5.01x and 5.04x; matmul_par 1.97x and 1.98x; collatz_par 1.61x and 1.62x." src="assets/bench-light.svg" width="100%">
</picture>

Same algorithm in all three languages, identical output, best of 10 interleaved runs on a 4-core x86-64 VM. C is
compiled by the same clang 22 that Bolt uses, at `-O3 -march=native`. Rust uses its fastest settings
(`opt-level=3`, `target-cpu=native`).

**What "faster than C" means.** Bolt compiles to C, so anything Bolt does, a C programmer could also write by
hand. The C programs here are the plain code people normally write: the same loops as the Bolt version, the
standard `qsort`, a typical hand-written hash map. Bolt wins because its compiler rewrites plain code in ways
clang won't:

- it runs 16 loop iterations at once in SIMD lanes (mandelbrot, collatz);
- it interleaves loop nests (matmul);
- it stores `[bool]` arrays as bits (sieve);
- it inlines recursion into itself (fib, which then makes far fewer calls).

Bolt's built-ins are also faster: a radix sort, SwissTable-style hash maps and arena strings. The
[performance guide](docs/performance.md) explains every result and what it would take to match it by hand.

<details>
<summary><b>Full results table</b></summary>

#### Single-threaded

| benchmark | Bolt (s) | Bolt --safe (s) | C (s) | Rust (s) | Bolt vs C | Bolt vs Rust | same output |
|---|---:|---:|---:|---:|---|---|---|
| fib | 0.015 | 0.015 | 0.517 | 0.584 | **34.5x faster** ¹ | **38.9x faster** ¹ | yes |
| sort (1 thread) | 0.453 | 0.467 | 2.961 | 0.505 | **6.54x faster** ² | **1.11x faster** ² | yes |
| mandelbrot | 0.293 | 0.298 | 1.522 | 1.492 | **5.19x faster** ³ | **5.09x faster** ³ | yes |
| matmul | 0.094 | 0.093 | 0.277 | 0.286 | **2.95x faster** ³ | **3.04x faster** ³ | yes |
| sieve | 0.381 | 0.377 | 0.618 | 0.551 | **1.62x faster** ⁴ | **1.45x faster** ⁴ | yes |
| hashmap | 0.477 | 0.474 | 0.689 | 0.856 | **1.44x faster** | **1.79x faster** | yes |
| strings | 0.331 | 0.337 | 0.496 | 0.483 | **1.50x faster** ⁶ | **1.46x faster** ⁶ | yes |
| nbody | 1.549 | 1.547 | 2.102 | 1.514 | **1.36x faster** ⁵ | tie (within noise) ⁵ | yes |

#### Multi-threaded (Bolt `par for` vs C pthreads vs Rust `std::thread::scope`)

| benchmark | Bolt (s) | Bolt --safe (s) | C (s) | Rust (s) | Bolt vs C | Bolt vs Rust | same output |
|---|---:|---:|---:|---:|---|---|---|
| sort (automatic, all cores) | 0.244 | 0.233 | 2.969 | 0.491 | **12.2x faster** ² | **2.01x faster** ² | yes |
| mandelbrot_par | 0.076 | 0.076 | 0.381 | 0.383 | **5.01x faster** ³ | **5.04x faster** ³ | yes |
| matmul_par | 0.060 | 0.061 | 0.118 | 0.119 | **1.97x faster** ³ | **1.98x faster** ³ | yes |
| collatz_par | 0.256 | 0.257 | 0.411 | 0.414 | **1.61x faster** ³ | **1.62x faster** ³ | yes |

¹ Bolt inlines a small recursive function into itself once, so `fib(n - 1) + fib(n - 2)` becomes `fib(n - 2) + fib(n - 3) + fib(n - 3) + fib(n - 4)`. `fib` has no side effects, so LLVM computes `fib(n - 3)` only once. The program makes far fewer calls: for `fib(32)`, 0.2 million against C's 3.5 million (counted with callgrind), and the gap grows with `n`. Each call is no faster than in C. This shows what the compiler can do with plain recursive code, not how fast function calls are. Written by hand, the same rewrite would speed up C and Rust as well.

² Each language's standard sort. Bolt's `sort()` is a radix sort and goes parallel by itself on big arrays. C's `qsort` is a comparison sort that calls a function through a pointer for every comparison. Rust's `sort_unstable` is a fast single-threaded comparison sort; the standard library has no parallel sort (the `rayon` crate has one). This compares the libraries, not the generated code: a radix sort written in C would be about as fast as Bolt's. `sort (1 thread)` was run with `BOLT_THREADS=1`.

³ Bolt runs 16 mandelbrot points or Collatz numbers at once in SIMD lanes, inlining `steps()` into the vector loop for collatz. It unroll-and-jams matmul's loop nest so each value loaded from memory is used several times ([how](docs/performance.md#mandelbrot-from-a-tie-to-5x-faster)). LLVM does none of this by itself, so the identical plain loops in C and Rust don't get it. The output stays bit-identical. Hand-written SIMD intrinsics or hand-blocked loops in C or Rust would close the gap.

⁴ Bolt stores this `[bool]` array as bits, 8 per byte, because the compiler proved nothing can tell the difference (Bolt never hands out the address of an element). C's `bool` array and Rust's `Vec<bool>` use a byte per element, so the 100 MB array is 12.5 MB in Bolt. A hand-written bitset in C or Rust would close the gap. Times depend on memory and page faults, which vary on a shared VM: Rust's best has ranged from 0.55 s to 0.83 s across runs.

⁵ Bolt and Rust compile nbody to nearly the same machine code and both run at the CPU's limit for its chain of dependent operations, so they tie ([why](docs/performance.md#nbody-a-tie-with-rust-and-faster-than-c)). The plain C version is slower because clang doesn't fully unroll its loops over the 5 bodies. With `#pragma clang loop unroll(full)` added, C takes 1.86 s, still 1.2x slower than Bolt.

⁶ Bolt 1.5 builds `a + b + c` and f-strings in one step: it adds up the lengths, then copies each part once, appending in place when the left side is the newest string. `to_str(int)` inside such a chain writes its digits straight into a stack buffer instead of making a string of its own. Bolt 1.4 took 0.385 s on the same machine in the same session. These numbers come from a separate, later session than the rows above.

On this shared VM, differences under about 5% are noise. The memory-heavy benchmarks (strings, hashmap, sieve) can vary by 10% between runs.

Reproduce with `python3 bench/run.py` (sources in `bench/bolt/`, `bench/c/` and `bench/rust/`).

</details>

## Install

You need **Python 3.8+** and a C compiler: **clang** (recommended), **gcc**, or **zig**. No C compiler?
`python3 -m pip install ziglang` installs a self-contained one (clang 22) on any platform, and Bolt finds it
automatically ([details](docs/cli.md#choosing-the-c-backend)).

**Linux and macOS**

```sh
git clone https://github.com/DevMatyz/bolt-code.git
cd bolt-code
./install.sh                 # links `bolt` into ~/.local/bin
bolt run examples/hello.bt
```

**Windows** (PowerShell)

```powershell
git clone https://github.com/DevMatyz/bolt-code.git
cd bolt-code
powershell -ExecutionPolicy Bypass -File install.ps1   # adds bolt to PATH, installs zig if needed
bolt run examples\hello.bt                             # in a new terminal
```

Or run it in place without installing: `./bin/bolt run examples/hello.bt` (`bin\bolt run ...` on Windows).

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

## Build real things

A web server with a JSON API ([full example](examples/http_server.bt)):

```rust
import "http"
import "json"

fn main() {
    let server = tcp_listen(8080)
    loop {
        let conn = tcp_accept(server)
        let req = http_read_request(conn)
        var reply = json_obj()
        reply = json_add_str(reply, "hello", http_query_param(req, "name"))
        http_respond(conn, 200, "application/json", json_end(reply))
        tcp_close(conn)
    }
}
```

| Example | What it shows |
|---|---|
| [`http_server.bt`](examples/http_server.bt) | A web server: HTML page, JSON API, POST echo, one thread per request |
| [`discord_bot.bt`](examples/discord_bot.bt) | A real-time Discord bot on the WebSocket gateway: `!ping`, `!roll`, `!fib` |
| [`discord_webhook.bt`](examples/discord_webhook.bt) | Post a message with an embed to a Discord channel |
| [`parallel.bt`](examples/parallel.bt) | `par for` on every core |
| [`calc.bt`](examples/calc.bt) | A calculator with enums, `match` and tests |
| [`life.bt`](examples/life.bt), [`wordcount.bt`](examples/wordcount.bt), [`guess.bt`](examples/guess.bt) | Game of life, word counting, a guessing game |

[Building real programs](docs/apps.md) walks through web servers, API clients, Discord bots and C libraries, and
is honest about what Bolt can't do yet.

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
  random numbers, timing, O(n) parallel radix `sort`, SwissTable-style hash maps, arena-allocated strings
- **System and network:** TCP sockets, environment variables, shell commands, and the `json` and `http`
  (client with https, plus server helpers) modules
- **Modules** with `import "file"` and **C interop** with `extern fn`
- **Threads:** `spawn f(x)` runs a function on a background thread, `join(t)` gets its result; typed
  channels (`chan[T]` with `send`, `recv`, `for v in c`) and `mutex` for sharing
- **Garbage collector:** memory is reclaimed automatically, with every thread's heap collected together
- **Multi-core in one keyword:** `par for i in 0..n { ... }` with automatic reductions and compile-time data-race checks
- **Two build modes:** fastest by default, or `--safe` with bounds and division checks (hoisted out of loops, so nearly free)
- **Built-in testing:** `bolt test` runs every `test_` function, each isolated in its own process
- **Compile-time array lengths:** arrays made from literals that never change size get constant `len()`, fully
  unrolled loops, inlined helpers and stack storage, automatically
- **Packed bool arrays:** `[false; n]` is stored as bits when the compiler proves it's safe: 8x less memory
- **Automatic loop optimizations:** loops with a data-dependent `while` (even one inside a called function) run
  16 iterations at once in SIMD lanes, and matrix-style loop nests are unroll-and-jammed, both proven not to
  change the output
- **Recursion inlined into itself:** small recursive functions expose repeated calls that LLVM then merges

## Documentation

Start with the **[10-minute tour](docs/tour.md)**. Everything else is listed on the [docs home page](docs/README.md).

| Doc | What's in it |
|---|---|
| [Tour](docs/tour.md) | Bolt in 10 minutes, with runnable examples |
| [Language guide](docs/guide.md) | The full language, start to finish |
| [Standard library reference](docs/reference.md) | Every built-in function, plus the `json`, `http` and `strings` modules |
| [Building real programs](docs/apps.md) | Web servers, API clients, Discord bots, command-line tools, C libraries |
| [CLI reference](docs/cli.md) | Installing on each OS, `bolt run / build / test / check / emit-c`, flags |
| [Performance & benchmarks](docs/performance.md) | Bolt vs C and Rust numbers, and why |

## Project layout

```
bin/bolt              the command-line tool (bin/bolt.cmd on Windows)
compiler/boltc.py     the compiler: parser, type checker, optimizer, C generator (Python)
compiler/runtime.h    the runtime (strings arena, thread pool, sockets, I/O) included in every program
lib/                  modules written in Bolt: json, http, strings (import "json")
examples/             example programs
tests/                regression tests: python3 tests/run.py
bench/                Bolt vs C vs Rust benchmarks: python3 bench/run.py (chart: bench/chart.py)
assets/               logo and benchmark charts
docs/                 documentation (start at docs/README.md)
```

## Status & limitations

Bolt 1.6 is a complete, usable language for command-line tools, web services, bots, algorithms, simulations,
data crunching and competitive programming, on Linux, macOS and Windows. Things it does **not** have yet:
generics, closures, a GUI toolkit, async I/O and a package manager. Memory is reclaimed by a conservative,
stop-the-world garbage collector (see [Garbage collection](docs/guide.md#21-garbage-collection-and-memory));
no collection runs while a `par for` is in progress.

## License

MIT. See [LICENSE](LICENSE).
