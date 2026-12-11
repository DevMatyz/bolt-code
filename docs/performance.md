# Performance

## The honest summary

No language can promise to be faster than Rust at everything. Rust already compiles to highly optimized machine
code through LLVM, the same optimizer Bolt uses (via clang). What Bolt does:

- **Beats Rust on mandelbrot by 5x and on matmul by 3x**, by restructuring two kinds of loop that LLVM leaves
  alone: it runs 16 iterations of a loop with a data-dependent `while` at once in SIMD lanes, and it interleaves
  matrix-style loop nests so each value loaded is used several times. The output stays bit-identical. Rust gets
  the same speed only from hand-written SIMD or hand-blocked loops. See
  [mandelbrot](#mandelbrot-from-a-tie-to-5x-faster) and [matmul](#matmul-from-a-tie-to-3x-faster) below.
- **Matches Rust** on the rest of raw compute (nbody, collatz). Same backend, same machine code.
- **Beats Rust where its built-ins are smarter by default:** strings, hash maps and sorting (1.08x to 1.48x
  faster single-threaded).
- **Beats Rust on the prime sieve by 1.65x**, because Bolt can store a `[bool]` array as bits and Rust's
  `Vec<bool>` cannot. See [the sieve section](#sieve-from-a-tie-to-165x-faster) below.
- **Makes multi-core easy:** one keyword, `par for`, spreads a loop across every core with dynamic load balancing
  and reductions. It is at least as fast as hand-written multi-threaded Rust, with no extra code, and faster
  where the loop optimizations above apply.
- **Ties nbody**, the benchmark Rust used to win by 1.6x. Bolt now works out array lengths at compile time, as Rust
  does. Both languages now run nbody at the speed limit of the CPU, so neither can win it without changing the
  program's output. Details below.

## Results

Same algorithm in both languages, identical output, best of 10 interleaved runs on a
shared 4-core x86-64 cloud VM (so differences under about 5% are noise). Rust is built with its fastest settings
(`-C opt-level=3 -C target-cpu=native -C codegen-units=1 -C panic=abort`). Bolt uses its defaults, with clang 22 as the C backend
(Rust 1.97 uses LLVM 22 as well).
Reproduce with `python3 bench/run.py` (sources in `bench/bolt/` and `bench/rust/`).

### Single-threaded (Bolt vs Rust)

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

### Multi-threaded (Bolt `par for` vs Rust `std::thread::scope`)

| benchmark | Bolt (s) | Bolt --safe (s) | Rust (s) | Bolt vs Rust | same output |
|---|---:|---:|---:|---|---|
| mandelbrot_par | 0.076 | 0.076 | 0.382 | **5.04x faster** ³ | yes |
| matmul_par | 0.064 | 0.066 | 0.138 | **2.16x faster** ³ | yes |
| sort (automatic, all cores) | 0.250 | 0.247 | 0.516 | **2.07x faster** ¹ | yes |
| collatz_par | 0.421 | 0.422 | 0.416 | tie (within noise) | yes |

¹ Bolt's `sort()` goes parallel by itself on big arrays. Rust's standard library has no parallel sort (the `rayon` crate has one), so this compares against Rust's single-threaded `sort_unstable`.

² Bolt stores this `[bool]` array as bits, 8 per byte, because the compiler proved nothing can tell the difference (Bolt never hands out the address of an element). Rust's `Vec<bool>` must use a byte per element, so the 100 MB array is 12.5 MB in Bolt. Both programs are the same loop over a plain bool array; a hand-written Rust bitset would close the gap, but `vec![false; n]` cannot. The array is big enough that times depend on memory and page faults, which vary on a shared VM: across runs Bolt stayed at 0.38 s while Rust's best ranged from 0.63 s to 0.83 s (1.6x to 2.2x).

³ Bolt runs 16 mandelbrot points at once in SIMD lanes, and unroll-and-jams matmul's loop nest so each value loaded from memory is used several times ([how](performance.md#mandelbrot-from-a-tie-to-5x-faster)). LLVM does neither by itself, so Rust's identical plain loops don't get them. The output stays bit-identical. Hand-written SIMD or hand-blocked loops in Rust would close the gap. matmul's times vary more between runs on this VM: across three runs Bolt was 3.0x to 3.5x faster single-threaded and 1.95x to 2.3x faster with `par for`.

The multi-threaded Rust versions use only the standard library: scoped threads with the same dynamic chunking
(an atomic counter) that Bolt's thread pool uses, and `iter_mut().zip()` in matmul so Rust can drop its bounds checks.

### What `par for` buys you (Bolt vs Bolt, 4 cores)

| program | `for` | `par for` | speedup |
|---|---:|---:|---:|
| mandelbrot | 0.298 s | 0.076 s | 3.9x |
| matmul | 0.109 s | 0.064 s | 1.7x |

## What makes Bolt fast

1. **Native code, whole-program optimization.** Bolt compiles to C, and `clang -O3 -march=native` compiles that.
   The whole program, imports and runtime included, is one translation unit, so the optimizer sees and can
   inline everything. There is no VM, JIT warm-up or garbage collector.
2. **`par for` and a persistent thread pool.** Workers start once and spin briefly before sleeping, so starting a
   `par for` costs microseconds. Iterations are claimed in chunks from an atomic counter, so uneven work balances
   automatically. Reductions are per-thread and padded to separate cache lines, so threads don't contend for them.
3. **Arena strings with free appends.** Strings are allocated by bumping a pointer in a per-thread arena.
   Arena strings carry no NUL terminator, so a string built right after another is *adjacent* to it in memory,
   and `a + b` on adjacent strings copies nothing. Appending to the most recently built string extends it in place.
   `s += x` in a loop is therefore amortized O(len(x)). In the first version of Bolt this pattern was O(n²) and the
   strings benchmark ran out of memory; now it is 1.48x faster than Rust.
4. **Hash maps built for speed.** Open addressing with linear probing, a fast mixing hash, and stored hashes for
   string keys, so growing the table never re-hashes strings and most mismatches are rejected without comparing
   bytes. Rust's default `HashMap` uses SipHash, which resists hash-flooding attacks but is slower.
5. **O(n) parallel sort.** `sort()` on numbers is an LSD radix sort that skips byte positions where every key
   agrees. On large arrays it runs in parallel: per-block histograms, global offsets, then a parallel scatter.
6. **Fast number formatting.** `to_str` and `print` produce integers two digits at a time from a lookup table.
7. **`--safe` costs almost nothing in loops.** In innermost `for` loops, array bounds are checked once before the
   loop instead of on every access. If the check fails, Bolt runs a fully checked copy of the loop, so the panic
   still happens at exactly the same iteration. Before this, `--safe` made matmul 2.1x slower; now it matches the
   default build.
8. **Compile-time array lengths.** When an array is made from a literal and nothing can change its size, the
   compiler knows its length (see [fixed-length arrays](guide.md#fixed-length-arrays-automatic)). `len()` becomes a
   constant, small loops over it are fully unrolled, small functions that receive it are inlined, and it lives on
   the stack, so LLVM can keep its elements in registers. This made nbody 1.6x faster. It also removes `--safe`
   bounds checks when the index is a constant after unrolling: `--safe` nbody went from 2.07 s to 1.55 s.
9. **Packed bool arrays.** A `[bool]` made with `[false; n]` is stored as bits, 8 per byte, whenever the compiler
   can prove nothing observes the difference (see [packed bool arrays](guide.md#packed-bool-arrays-automatic)).
   Bolt can do this because it never hands out the address of an array element. Rust's `Vec<bool>` and C's
   `bool[]` must use a byte per element, because code can take `&mut v[i]`. The sieve benchmark's 100 MB flag
   array becomes 12.5 MB, so 8x less data moves between memory and the cache.
10. **The newest LLVM available.** Bolt picks the newest clang it can find, including the clang 22 in the
    `ziglang` pip package ([details](cli.md#choosing-the-c-backend)). On the test machine, clang 22 made nbody
    about 2% faster than the system's clang 18. The other benchmarks were unchanged, within noise.
11. **SIMD across loop iterations.** A `for` loop whose body runs a data-dependent `while` (an escape-time
    fractal, an iterative solver) runs 16 iterations at once, one per SIMD lane, with masks for the lanes that
    are done. LLVM won't vectorize such loops. Results stay bit-identical. This made mandelbrot 5x faster
    ([details](#mandelbrot-from-a-tie-to-5x-faster)).
12. **Unroll-and-jam with scalar replacement.** In loop nests like matrix multiplication, Bolt runs 4 iterations
    of the outer loops together so every value loaded from memory is used several times, and keeps the values
    being summed in registers. A dependence test proves that each array element is still updated in the original
    order, so results stay bit-identical. This made matmul 3x faster ([details](#matmul-from-a-tie-to-3x-faster)).

## nbody: from 1.6x slower to a tie, and why it can't be a win

nbody simulates 5 planets for 50 million time steps. Rust's `vec!` of 5 bodies has a length LLVM knows at compile
time, so it fully unrolls and vectorizes the loop over pairs of bodies. Bolt used to keep every array's length in
a heap header that the optimizer can't treat as constant, so it lost: 2.46 s against 1.52 s.

Bolt now infers the length itself. The 5-body literal is only ever indexed and passed to `energy` and `advance`,
so its length is 5 everywhere. `len(b)` becomes 5, both pair loops are fully unrolled, `advance` is inlined into
the time-step loop, and the bodies move to the stack, where LLVM can keep them in registers. Bolt and Rust
now compile nbody to nearly the same machine code (238 and 232 instructions per time step, both keeping the
bodies in registers rather than in the array) and run within 2% of each other, which is within this machine's noise.

**Why not faster than Rust?** Every time step needs the positions from the previous one: position → distance →
square root → division → velocity → position. That chain of dependent floating-point operations takes about
85 CPU cycles (about 30 ns), and both programs run at exactly that speed. The arithmetic is not what limits them:
a microbenchmark shows the square-root/divide unit could finish a step's 10 square roots and 10 divisions in about
14 ns. To go faster, a compiler would have to change the order of the operations. That changes the rounding,
so the program would print different numbers than Rust. Bolt doesn't do that by default. Other approaches were
tried and none helped: a struct-of-arrays layout was slower, splitting the loops gave no gain, wider vectors gave
no gain, and `--fast-math` was slower *and* changed the output.

If the number of bodies is only known at run time (read from input), neither compiler can unroll. Then Bolt is
the faster of the two: hiding the length from Rust's optimizer with `std::hint::black_box` makes the same Rust
program take 3.45 s, against 2.46 s for Bolt.

## sieve: from a tie to 1.65x faster

The sieve marks every multiple of every prime below 100 million in a `[bool]` array. Bolt's version and Rust's
are the same 12 lines. With one byte per flag the array is 100 MB, far bigger than any cache, so both programs
spent their time waiting for memory and tied.

Bolt now packs that array into bits. The compiler only does this when it can prove nothing could notice:

- the array is created with `[false; n]` or `[true; n]` and is large (over 64 elements, or a length known only at
  run time);
- it is only read with `a[i]`, written with `a[i] = v`, measured with `len`, looped over with `for`, or passed to
  functions that do the same;
- it is never written from inside `par for` (two threads setting neighbouring bits would share a byte), printed,
  pushed to, copied or reassigned.

Rust cannot do this for a `Vec<bool>`: any code can take `&mut v[i]`, which must point at a real byte. Bolt never
hands out element addresses, so the choice is the compiler's to make. With 12.5 MB of flags instead of 100 MB,
the sieve runs in 0.38 s against Rust's 0.63 s to 0.83 s. A bit read costs a shift and a mask, and a bit write is
branchless. `--safe` keeps its bounds checks on
packed arrays (they check the element index, not the word index).

To get the same in Rust you would write a bitset by hand or use a crate such as `bitvec`.

## mandelbrot: from a tie to 5x faster

mandelbrot checks the 16 million points of a 4000×4000 grid to see which stay bounded for 100 iterations. Each
point runs a `while` loop that stops as soon as the point escapes, so every point loops a different number of
times. LLVM only vectorizes loops whose trip count is known when they start, so Rust and the old Bolt both
computed one point at a time. Each step of a point needs the result of the step before, so the CPU spent most of
its time waiting for the previous multiply or add to finish, with one of the 8 double-precision slots of its
512-bit vector registers in use.

Bolt now runs 16 neighbouring points at once, one per SIMD lane (two AVX-512 registers per variable on the test
machine). The `while` loop goes on while any lane still needs it. A lane whose point has escaped is masked off and
keeps its values. One instruction now advances 8 points instead of 1, and the two registers are independent, so
the CPU always has work while it waits for a result. Neighbouring points usually escape at about the same time,
so little work is wasted on finished lanes. Every lane performs exactly the operations of the plain loop in the
same order, so the output is bit-identical to Rust's: 0.30 s against 1.49 s, and 0.076 s against 0.38 s with
`par for` on 4 cores.

The compiler does this for any `for` loop whose body contains a data-dependent `while` and uses only numbers,
arithmetic, comparisons, `if` and `while` (the [guide](guide.md#automatic-loop-optimizations) lists the exact rules).
Rust can get the same speed from hand-written SIMD, for example by processing points in chunks of 8 with
`std::simd` (nightly only) or the `wide` crate. The benchmark compares the same plain loop in both languages.
With gcc as the backend Bolt uses 8 lanes, because gcc compiles 16-lane code poorly.

## matmul: from a tie to 3x faster

matmul multiplies two 1000×1000 matrices with the cache-friendly `i`, `k`, `j` loop order. Both compilers
vectorize the inner `j` loop, but every multiply-add in it loads `b[k*n + j]`, loads `c[i*n + j]` and stores it
back: three memory operations for two floating-point operations. The loop is limited by loads and stores, not by
arithmetic, and LLVM doesn't restructure loop nests to fix that unless asked.

Bolt now does unroll-and-jam. It runs 4 iterations of `i` together, then 4 of `k` inside them, so each pass of the
inner loop does a 4×4 block: 16 multiply-adds that share 4 loads of `b` and 4 values of `c`. Those `c` values are
loaded once into registers, updated 4 times and stored once. That is 16 multiply-adds per 12 memory operations
instead of 1 per 3, so the arithmetic units are kept busy.

The compiler only does this when a dependence test on the index expressions proves it changes nothing. Here each
element of `c` still receives its additions in exactly the original order (`k` ascending), so the output is
bit-identical to Rust's. `a`, `b` and `c` are created in the same function, so Bolt knows they are different
arrays. For arrays received as parameters, which might be the same array, it compares their addresses at run time
and uses the plain loop if two overlap. `--safe` checks once before the nest that every index is in bounds, so the
fast version runs in safe mode too. Result: 0.11 s against 0.32 s, and 0.064 s against 0.138 s with `par for`.
(Across three runs: 3.0x to 3.5x faster single-threaded, 1.95x to 2.3x with `par for`.)

A Rust programmer can match this by blocking the loops by hand, and a BLAS-backed library (`faer`, or `ndarray` with
OpenBLAS) is faster than both for large matrices. Bolt's point is that the plain triple loop gets most of the way
there by itself.

## Semantics that keep results identical to Rust

- Integer overflow wraps (`-fwrapv`), like Rust's release builds.
- Floating-point math is strict IEEE 754: FMA contraction is off (`-ffp-contract=off`), so `a * b + c` rounds
  exactly as written, as in Rust. Pass `--fast-math` to allow FMA and reassociation.
- Float reductions in `par for` add in a different order than a sequential loop, so their last digits can vary.
  Integer reductions are exact.

## Tips for fast Bolt code

- If a loop's iterations are independent, write `par for`. Use reductions (`total += x`, `best = max(best, x)`)
  instead of collecting results and summing them afterwards.
- Use flat arrays (`[f64]` of size `w * h`, indexed with `y * w + x`) in hot loops. They suit the cache, and
  `--safe` can hoist their bounds checks.
- Create arrays at their final size with `[0; n]` (zeroed memory, nearly free) instead of many `push` calls when
  you know the size.
- Build strings freely with `+` and `+=`. It's fast now.
- Write matrix-style nests as plain `for` loops over flat arrays with indexes like `i * n + j`. Bolt can then
  interleave them (unroll-and-jam, item 12 above). Keep a `while` loop that runs a different number of times for
  each iteration (an escape-time or convergence loop) free of calls and array accesses, so Bolt can run 16
  iterations of the loop around it at once (item 11). The [guide](guide.md#automatic-loop-optimizations) lists
  the exact rules.
- For a fixed set of things (the planets of a simulation, the corners of a shape), build the array with a literal
  and don't `push` to it. Bolt then knows its length at compile time (see item 8 above).
- Try `--cc gcc`: for some programs (deep recursion such as `fib`) gcc generates noticeably faster code than
  clang (0.34 s vs 0.52 s for fib on the test machine). For others clang wins.
- Try `--fast-math` for float-heavy code that doesn't need bit-exact results.
- `bolt emit-c` shows exactly what Bolt generates.
