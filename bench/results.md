## Single-threaded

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

## Multi-threaded (Bolt `par for` vs C pthreads vs Rust `std::thread::scope`)

| benchmark | Bolt (s) | Bolt --safe (s) | C (s) | Rust (s) | Bolt vs C | Bolt vs Rust | same output |
|---|---:|---:|---:|---:|---|---|---|
| sort (automatic, all cores) | 0.244 | 0.233 | 2.969 | 0.491 | **12.2x faster** ² | **2.01x faster** ² | yes |
| mandelbrot_par | 0.076 | 0.076 | 0.381 | 0.383 | **5.01x faster** ³ | **5.04x faster** ³ | yes |
| matmul_par | 0.060 | 0.061 | 0.118 | 0.119 | **1.97x faster** ³ | **1.98x faster** ³ | yes |
| collatz_par | 0.256 | 0.257 | 0.411 | 0.414 | **1.61x faster** ³ | **1.62x faster** ³ | yes |

¹ Bolt inlines a small recursive function into itself once, so `fib(n - 1) + fib(n - 2)` becomes `fib(n - 2) + fib(n - 3) + fib(n - 3) + fib(n - 4)`. `fib` has no side effects, so LLVM computes `fib(n - 3)` only once. The program makes far fewer calls: for `fib(32)`, 0.2 million against C's 3.5 million (counted with callgrind), and the gap grows with `n`. Each call is no faster than in C. This shows what the compiler can do with plain recursive code, not how fast function calls are. Written by hand, the same rewrite would speed up C and Rust as well.

² Each language's standard sort. Bolt's `sort()` is a radix sort and goes parallel by itself on big arrays. C's `qsort` is a comparison sort that calls a function through a pointer for every comparison. Rust's `sort_unstable` is a fast single-threaded comparison sort; the standard library has no parallel sort (the `rayon` crate has one). This compares the libraries, not the generated code: a radix sort written in C would be about as fast as Bolt's. `sort (1 thread)` was run with `BOLT_THREADS=1`.

³ Bolt runs 16 mandelbrot points or Collatz numbers at once in SIMD lanes, inlining `steps()` into the vector loop for collatz. It unroll-and-jams matmul's loop nest so each value loaded from memory is used several times ([how](../docs/performance.md#mandelbrot-from-a-tie-to-5x-faster)). LLVM does none of this by itself, so the identical plain loops in C and Rust don't get it. The output stays bit-identical. Hand-written SIMD intrinsics or hand-blocked loops in C or Rust would close the gap.

⁴ Bolt stores this `[bool]` array as bits, 8 per byte, because the compiler proved nothing can tell the difference (Bolt never hands out the address of an element). C's `bool` array and Rust's `Vec<bool>` use a byte per element, so the 100 MB array is 12.5 MB in Bolt. A hand-written bitset in C or Rust would close the gap. Times depend on memory and page faults, which vary on a shared VM: Rust's best has ranged from 0.55 s to 0.83 s across runs.

⁵ Bolt and Rust compile nbody to nearly the same machine code and both run at the CPU's limit for its chain of dependent operations, so they tie ([why](../docs/performance.md#nbody-a-tie-with-rust-and-faster-than-c)). The plain C version is slower because clang doesn't fully unroll its loops over the 5 bodies. With `#pragma clang loop unroll(full)` added, C takes 1.86 s, still 1.2x slower than Bolt.

⁶ Bolt 1.5 builds `a + b + c` and f-strings in one step: it adds up the lengths, then copies each part once, appending in place when the left side is the newest string. `to_str(int)` inside such a chain writes its digits straight into a stack buffer instead of making a string of its own. Bolt 1.4 took 0.385 s on the same machine in the same session. These numbers come from a separate, later session than the rows above.

On this shared VM, differences under about 5% are noise. The memory-heavy benchmarks (strings, hashmap, sieve) can vary by 10% between runs.

Best of 10 interleaved runs on a 4-core x86-64 VM. Bolt and C both use clang 22 (C with `-O3 -march=native
-fno-math-errno -ffp-contract=off`); Rust uses `-C opt-level=3 -C target-cpu=native -C codegen-units=1
-C panic=abort`. Produced by `python3 bench/run.py 10`, with `BOLT_THREADS=1` for `sort (1 thread)`.
