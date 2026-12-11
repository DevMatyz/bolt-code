# ⚡ Bolt

**Bolt is a small, statically typed, compiled programming language built for raw speed and a short learning curve.**
It reads like a mix of Rust, Go and Python. Bolt compiles through optimized C to native machine code, with no runtime,
no garbage collector and no VM.

```bolt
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

## Install

Requirements: **Python 3.8+** and **clang** (recommended) or **gcc**, on Linux or macOS (use WSL on Windows).
Bolt uses the newest clang it finds; `python3 -m pip install ziglang` provides a current one (clang 22) if
your system's is old ([details](docs/cli.md#choosing-the-c-backend)).

```sh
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

| | |
|---|---|
| [Language guide](docs/guide.md) | The full language, start to finish |
| [Standard library reference](docs/reference.md) | Every built-in function |
| [CLI reference](docs/cli.md) | `bolt run / build / check / emit-c` and flags |
| [Performance & benchmarks](docs/performance.md) | Bolt vs Rust numbers, and why |
| [examples/](examples) | Runnable programs: calculator (enums, match, tests), fizzbuzz, word count, game of life, guessing game, parallel primes, modules, C interop |

## Is it faster than Rust?

**Yes: Bolt wins 10 of the 12 comparisons below and ties the other two.** It is 5x faster at mandelbrot and 3x
faster at matrix multiplication, because the compiler runs loop iterations side by side in SIMD lanes and
interleaves loop nests, which LLVM doesn't do for Rust, with bit-identical output. It is 1.65x faster at the
prime sieve and 1.08x to 1.48x faster at strings, hash maps, sorting and recursion. nbody and collatz tie.
With `par for` it uses every core with one keyword.

Same algorithms, identical output, best of 10 interleaved runs on a 4-core VM (`python3 bench/run.py`).
Differences under about 5% are noise on this machine:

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

The [performance guide](docs/performance.md) explains every result, including why nbody is a tie rather than a
win (both languages hit the same hardware limit) and how the comparisons were kept fair.

## Project layout

```
bin/bolt              the command-line tool
compiler/boltc.py     lexer, parser, type checker, optimizer, C code generator (~4.6k lines of Python)
compiler/runtime.h    the runtime (strings arena, thread pool, I/O) included in every program
lib/                  standard library modules written in Bolt (import "strings")
examples/             example programs
tests/                regression tests: tests/run.sh
bench/                Bolt vs Rust benchmarks: python3 bench/run.py
docs/                 documentation
```

## Status & limitations

Bolt 1.2 is a complete, usable language for command-line tools, algorithms, simulations, data crunching and
competitive programming. Things it does **not** have yet: generics, closures, general-purpose threads
(`par for` covers data parallelism), and a package manager. Memory is freed at exit or with `free()`; there is no GC
(see [Memory model](docs/guide.md#20-memory-model)).
