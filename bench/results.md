## Single-threaded (Bolt vs Rust)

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

## Multi-threaded (Bolt `par for` vs Rust `std::thread::scope`)

| benchmark | Bolt (s) | Bolt --safe (s) | Rust (s) | Bolt vs Rust | same output |
|---|---:|---:|---:|---|---|
| mandelbrot_par | 0.076 | 0.076 | 0.382 | **5.04x faster** ³ | yes |
| matmul_par | 0.064 | 0.066 | 0.138 | **2.16x faster** ³ | yes |
| sort (automatic, all cores) | 0.250 | 0.247 | 0.516 | **2.07x faster** ¹ | yes |
| collatz_par | 0.421 | 0.422 | 0.416 | tie (within noise) | yes |

¹ Bolt's `sort()` goes parallel by itself on big arrays. Rust's standard library has no parallel sort (the `rayon` crate has one), so this compares against Rust's single-threaded `sort_unstable`.

² Bolt stores this `[bool]` array as bits, 8 per byte, because the compiler proved nothing can tell the difference (Bolt never hands out the address of an element). Rust's `Vec<bool>` must use a byte per element, so the 100 MB array is 12.5 MB in Bolt. Both programs are the same loop over a plain bool array; a hand-written Rust bitset would close the gap, but `vec![false; n]` cannot. The array is big enough that times depend on memory and page faults, which vary on a shared VM: across runs Bolt stayed at 0.38 s while Rust's best ranged from 0.63 s to 0.83 s (1.6x to 2.2x).

³ Bolt runs 16 mandelbrot points at once in SIMD lanes, and unroll-and-jams matmul's loop nest so each value loaded from memory is used several times ([how](../docs/performance.md#mandelbrot-from-a-tie-to-5x-faster)). LLVM does neither by itself, so Rust's identical plain loops don't get them. The output stays bit-identical. Hand-written SIMD or hand-blocked loops in Rust would close the gap. matmul's times vary more between runs on this VM: across three runs Bolt was 3.0x to 3.5x faster single-threaded and 1.95x to 2.3x faster with `par for`.

Best of 10 interleaved runs, C backend clang 22.
