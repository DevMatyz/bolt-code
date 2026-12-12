# Performance

## The honest summary

Bolt compiles to C, and clang compiles that C with LLVM, the same optimizer Rust uses. So Bolt can't beat *every*
C program: whatever Bolt generates, a person could also write in C by hand. What Bolt does is get there from plain
code. On 12 benchmarks, each written the plain way in Bolt, C and Rust with the same algorithm:

- **Bolt is faster than C in all 12 and faster than Rust in 11, with identical output.** nbody ties Rust.
- **Loops the compiler restructures, 1.6x to 5x faster than C and Rust.** Bolt runs 16 iterations of a loop with a
  data-dependent `while` at once in SIMD lanes (mandelbrot, collatz), even when the `while` is inside a called
  function. It also interleaves matrix-style loop nests so each value loaded is used several times (matmul).
  LLVM does neither for C or Rust. See [mandelbrot](#mandelbrot-from-a-tie-to-5x-faster),
  [collatz](#collatz-simd-lanes-through-a-function-call) and [matmul](#matmul-from-a-tie-to-3x-faster).
- **A data layout C and Rust can't choose, 1.6x faster than C.** Bolt stores `[bool]` arrays as bits when nothing
  can tell the difference ([sieve](#sieve-from-a-tie-to-16x-faster)).
- **Recursion, 34x faster than C.** Bolt inlines small recursive functions into themselves, and LLVM then
  merges repeated calls. fib makes far fewer calls; each call is no faster. See [fib](#fib-34x-faster-than-c-by-making-fewer-calls).
- **Built-ins, 1.3x to 12x faster.** Bolt's radix sort beats C's `qsort` by 6.5x single-threaded. Its hash maps
  beat a typical hand-written C map by 1.4x. With arena strings, building, hashing and splitting strings is
  1.5x faster than C's `snprintf`, `realloc` and `memchr` code. These compare libraries, not generated code.
- **nbody: a tie with Rust, 1.36x faster than plain C.** Bolt and Rust both run it at the CPU's speed limit
  ([why](#nbody-a-tie-with-rust-and-faster-than-c)).
- **Multi-core in one keyword.** `par for` spreads a loop across every core with dynamic load balancing and
  reductions. It is at least as fast as hand-written pthreads C or scoped-thread Rust, with no extra code, and
  faster where the loop optimizations above apply.

## Results

Same algorithm in all three languages, identical output, best of 10 interleaved runs on a shared 4-core x86-64
cloud VM (so differences under about 5% are noise).

- **C** is compiled by the same clang 22 Bolt uses, with `-O3 -march=native -fno-math-errno -ffp-contract=off`.
  These are Bolt's floating-point settings, so both print the same digits. C is not given `-fwrapv`, so it keeps
  the extra optimizer freedom of undefined signed overflow.
- **Rust** is built with its fastest settings (`-C opt-level=3 -C target-cpu=native -C codegen-units=1
  -C panic=abort`). Rust 1.97 uses LLVM 22 as well.
- **Bolt** uses its defaults.

Reproduce with `python3 bench/run.py` (sources in `bench/bolt/`, `bench/c/` and `bench/rust/`).

### Single-threaded

| benchmark | Bolt (s) | Bolt --safe (s) | C (s) | Rust (s) | Bolt vs C | Bolt vs Rust | same output |
|---|---:|---:|---:|---:|---|---|---|
| fib | 0.015 | 0.015 | 0.517 | 0.584 | **34.5x faster** ¹ | **38.9x faster** ¹ | yes |
| sort (1 thread) | 0.453 | 0.467 | 2.961 | 0.505 | **6.54x faster** ² | **1.11x faster** ² | yes |
| mandelbrot | 0.293 | 0.298 | 1.522 | 1.492 | **5.19x faster** ³ | **5.09x faster** ³ | yes |
| matmul | 0.094 | 0.093 | 0.277 | 0.286 | **2.95x faster** ³ | **3.04x faster** ³ | yes |
| sieve | 0.381 | 0.377 | 0.618 | 0.551 | **1.62x faster** ⁴ | **1.45x faster** ⁴ | yes |
| hashmap | 0.477 | 0.474 | 0.689 | 0.856 | **1.44x faster** | **1.79x faster** | yes |
| strings | 0.331 | 0.337 | 0.496 | 0.483 | **1.50x faster** | **1.46x faster** | yes |
| nbody | 1.549 | 1.547 | 2.102 | 1.514 | **1.36x faster** ⁵ | tie (within noise) ⁵ | yes |

### Multi-threaded (Bolt `par for` vs C pthreads vs Rust `std::thread::scope`)

| benchmark | Bolt (s) | Bolt --safe (s) | C (s) | Rust (s) | Bolt vs C | Bolt vs Rust | same output |
|---|---:|---:|---:|---:|---|---|---|
| sort (automatic, all cores) | 0.244 | 0.233 | 2.969 | 0.491 | **12.2x faster** ² | **2.01x faster** ² | yes |
| mandelbrot_par | 0.076 | 0.076 | 0.381 | 0.383 | **5.01x faster** ³ | **5.04x faster** ³ | yes |
| matmul_par | 0.060 | 0.061 | 0.118 | 0.119 | **1.97x faster** ³ | **1.98x faster** ³ | yes |
| collatz_par | 0.256 | 0.257 | 0.411 | 0.414 | **1.61x faster** ³ | **1.62x faster** ³ | yes |

¹ Bolt inlines a small recursive function into itself once, so `fib(n - 1) + fib(n - 2)` becomes `fib(n - 2) + fib(n - 3) + fib(n - 3) + fib(n - 4)`. `fib` has no side effects, so LLVM computes `fib(n - 3)` only once. The program makes far fewer calls: for `fib(32)`, 0.2 million against C's 3.5 million (counted with callgrind), and the gap grows with `n`. Each call is no faster than in C. This shows what the compiler can do with plain recursive code, not how fast function calls are. Written by hand, the same rewrite would speed up C and Rust as well.

² Each language's standard sort. Bolt's `sort()` is a radix sort and goes parallel by itself on big arrays. C's `qsort` is a comparison sort that calls a function through a pointer for every comparison. Rust's `sort_unstable` is a fast single-threaded comparison sort; the standard library has no parallel sort (the `rayon` crate has one). This compares the libraries, not the generated code: a radix sort written in C would be about as fast as Bolt's. `sort (1 thread)` was run with `BOLT_THREADS=1`.

³ Bolt runs 16 mandelbrot points or Collatz numbers at once in SIMD lanes, inlining `steps()` into the vector loop for collatz. It unroll-and-jams matmul's loop nest so each value loaded from memory is used several times ([how](#mandelbrot-from-a-tie-to-5x-faster)). LLVM does none of this by itself, so the identical plain loops in C and Rust don't get it. The output stays bit-identical. Hand-written SIMD intrinsics or hand-blocked loops in C or Rust would close the gap.

⁴ Bolt stores this `[bool]` array as bits, 8 per byte, because the compiler proved nothing can tell the difference (Bolt never hands out the address of an element). C's `bool` array and Rust's `Vec<bool>` use a byte per element, so the 100 MB array is 12.5 MB in Bolt. A hand-written bitset in C or Rust would close the gap. Times depend on memory and page faults, which vary on a shared VM: Rust's best has ranged from 0.55 s to 0.83 s across runs.

⁵ Bolt and Rust compile nbody to nearly the same machine code and both run at the CPU's limit for its chain of dependent operations, so they tie ([why](#nbody-a-tie-with-rust-and-faster-than-c)). The plain C version is slower because clang doesn't fully unroll its loops over the 5 bodies. With `#pragma clang loop unroll(full)` added, C takes 1.86 s, still 1.2x slower than Bolt.

On this shared VM, differences under about 5% are noise. The memory-heavy benchmarks (strings, hashmap, sieve) can vary by 10% between runs.

The multi-threaded C and Rust versions use the same dynamic chunking that Bolt's thread pool uses (an atomic
counter), except matmul, which splits its rows into equal blocks. Rust uses `iter_mut().zip()` in matmul so it
can drop its bounds checks.

### What `par for` buys you (Bolt vs Bolt, 4 cores)

| program | `for` | `par for` | speedup |
|---|---:|---:|---:|
| mandelbrot | 0.293 s | 0.076 s | 3.9x |
| matmul | 0.094 s | 0.060 s | 1.6x |

## What makes Bolt fast

1. **Native code, whole-program optimization.** Bolt compiles to C, and `clang -O3 -march=native` compiles that.
   The whole program, imports and runtime included, is one translation unit, so the optimizer sees and can
   inline everything. There is no VM or JIT warm-up. The garbage collector
   (Bolt 1.6) only runs after 32 MB of new allocation and never during a `par for`; the benchmarks below that
   allocate little never trigger it, and on the strings benchmark it costs about 2%.
2. **`par for` and a persistent thread pool.** Workers start once and spin briefly before sleeping, so starting a
   `par for` costs microseconds. Iterations are claimed in chunks from an atomic counter, so uneven work balances
   automatically. Reductions are per-thread and padded to separate cache lines, so threads don't contend for them.
3. **Arena strings with free appends.** Strings are allocated by bumping a pointer in a per-thread arena.
   Arena strings carry no NUL terminator, so a string built right after another is *adjacent* to it in memory,
   and `a + b` on adjacent strings copies nothing. Appending to the most recently built string extends it in place.
   `s += x` in a loop is therefore amortized O(len(x)). In the first version of Bolt this pattern was O(n²) and the
   strings benchmark ran out of memory; now it is about 1.5x faster than C and Rust.
   A chain like `"user_" + to_str(i) + "_" + to_str(j)` (or the same f-string) is built in one step: the lengths are
   added up first, every part is copied once, and `to_str` of an integer writes its digits into a stack buffer
   instead of making a string of its own. That took the strings benchmark from 0.385 s to 0.331 s.
4. **Hash maps built for speed.** A SwissTable-style design: one control byte per slot, probed 8 slots at a time,
   keys and values side by side, and a fast mixing hash. `m[k] += 1` finds or inserts in one probe, and
   `if has(m, k) { ... m[k] ... }` looks the key up once ([details](#hash-maps-faster-than-c-and-rust)).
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
11. **SIMD across loop iterations.** A `for` or `par for` loop whose body runs a data-dependent `while` (an
    escape-time fractal, an iterative solver, a Collatz chain) runs 16 iterations at once, one per SIMD lane, with
    masks for the lanes that are done. Calls of small functions are inlined into the vector loop, integer `/` and
    `%` by constants are vectorized, and sums, maximums and minimums into outer variables become vector
    reductions. LLVM won't vectorize such loops. Results stay bit-identical. This made mandelbrot 5x faster
    ([details](#mandelbrot-from-a-tie-to-5x-faster)) and collatz 1.6x faster
    ([details](#collatz-simd-lanes-through-a-function-call)).
12. **Unroll-and-jam with scalar replacement.** In loop nests like matrix multiplication, Bolt runs 4 iterations
    of the outer loops together so every value loaded from memory is used several times, and keeps the values
    being summed in registers. A dependence test proves that each array element is still updated in the original
    order, so results stay bit-identical. This made matmul 3x faster ([details](#matmul-from-a-tie-to-3x-faster)).
13. **Recursion inlined into itself.** A small function that calls itself is compiled twice: an always-inlined
    copy, and the real function, which calls the copy. LLVM then sees two levels of the recursion at once and can
    merge calls that repeat. fib makes far fewer calls and runs 34x faster than in C
    ([details](#fib-34x-faster-than-c-by-making-fewer-calls)).

## fib: 34x faster than C by making fewer calls

`fib(42)` computes Fibonacci numbers by plain double recursion. Written out, that is about 870 million calls.
LLVM turns one of the two recursive calls into a loop, which halves the number of calls in C. Each call does almost
no work, so the benchmark measures how fast a CPU can make calls.

Bolt compiles a small, directly recursive function twice: an always-inlined copy, and the real function, which calls
the copy. Inside the real function, `fib(n - 1) + fib(n - 2)` therefore expands to
`fib(n - 2) + fib(n - 3) + fib(n - 3) + fib(n - 4)`. `fib` has no side effects, so LLVM sees that the two
`fib(n - 3)` calls must return the same value and makes only one. That removes a whole branch of the call tree at
every other level. For `fib(32)`, callgrind counts 0.2 million calls in Bolt's program against 3.5 million in C's,
and 22x fewer instructions. The difference grows with `n`, and `fib(42)` runs in 0.015 s against 0.52 s for C and
0.58 s for Rust. With gcc as the backend for both, Bolt takes 0.115 s and C 0.366 s.

**This is not faster function calls.** Each call costs what it costs in C. The program simply makes fewer of them,
because the compiler found work it could share. A C or Rust programmer could get the same result by unrolling the
recursion by hand, or by computing Fibonacci numbers with a loop. The point of the benchmark is that the plain
recursive code gets the speedup by itself. Bolt only does this for small functions (it would make large ones
much bigger) and never for `main` or functions containing `par for`.

## Hash maps: faster than C and Rust

The hashmap benchmark inserts 5 million integer keys and then looks up 10 million, half of them missing. C has no
hash map in its standard library, so `bench/c/hashmap.c` is a typical hand-written one: open addressing with
linear probing, a strong 64-bit mixing hash, growth at 50% load, and a separate array of "slot used" flags. Rust
uses `std::collections::HashMap`.

Bolt's maps are built like Google's SwissTable:

- Every slot has a **control byte**: empty, deleted, or 7 bits of the key's hash. A probe loads 8 control bytes as
  one 64-bit word and compares all 8 at once with a few integer operations. Keys are compared only where those 7
  bits match, so a lookup for a missing key usually never touches a key, and stops at the first group with an
  empty slot.
- **Keys and values are stored together**, so a hit costs one cache miss for the entry. (Bolt 1.2 kept them in
  separate arrays: one miss for the key and another for the value.) String keys also store their full hash, so
  growing never re-hashes strings.
- **The table grows at 3/4 load**, so it uses less memory than the C map and fits more of itself in the cache.
- **`m[k] += 1` probes once.** It finds the key or the free slot to insert it in during the same probe.
- **`if has(m, k) { ... m[k] ... }` looks the key up once.** When the compiler can prove the block doesn't change
  `m` or `k` before the read, the read uses the slot `has` found.

Result: 0.48 s against 0.69 s for C (1.44x) and 0.86 s for Rust (1.79x). Rust's `HashMap` is also a SwissTable,
but by default it hashes with SipHash, which resists deliberate collision attacks and is slower. Bolt's maps use
a fast mixing hash with no such protection, so don't key a Bolt map with untrusted input chosen to collide. The
new maps made this benchmark 1.5x faster than Bolt 1.2's maps did. They made the strings benchmark, whose map has
string keys, 3% to 6% slower.

## collatz: SIMD lanes through a function call

collatz finds the longest Collatz chain below 10 million, on all cores. The work is in a helper function:

```bolt
fn steps(start: i64) -> i64 {
    var n = start
    var s = 0
    while n != 1 {
        if n % 2 == 0 { n = n / 2 } else { n = 3 * n + 1 }
        s += 1
    }
    return s
}
...
par for i in 1..10_000_000 {
    let s = steps(i)
    best = max(best, s)
    total += s
}
```

Every number runs its `while` loop a different number of times, so LLVM can't vectorize it, and Bolt 1.2, C and
Rust all computed one number at a time per thread: about 0.41 s each. Bolt now applies its SIMD-lanes
transformation here too. It inlines `steps` into the loop for 16 numbers at once, turns `n % 2` and `n / 2` into
vector operations (division by a constant), and turns `best = max(best, s)` and `total += s` into per-lane
reductions that are combined after the loop. Each thread runs its share of the range 16 numbers at a time.

Lanes whose chain has ended sit idle until the longest chain in the group of 16 finishes, so about a third of
the lane work is wasted. It still pays: 0.256 s against 0.411 s for C and 0.414 s for Rust, 1.6x faster.

## nbody: a tie with Rust, and faster than C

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

**Against C.** The plain C version, with the same struct array and loops, takes 2.10 s. clang does not fully
unroll its loops over the 5 bodies, even though the count is a constant. Adding
`#pragma clang loop unroll(full)` to C's loops brings it to 1.86 s, still 1.2x slower than Bolt.

## sieve: from a tie to 1.6x faster

The sieve marks every multiple of every prime below 100 million in a `[bool]` array. The Bolt, C and Rust
versions are the same dozen lines. With one byte per flag the array is 100 MB, far bigger than any cache, so the
programs spend their time waiting for memory, and Bolt used to tie Rust.

Bolt now packs that array into bits. The compiler only does this when it can prove nothing could notice:

- the array is created with `[false; n]` or `[true; n]` and is large (over 64 elements, or a length known only at
  run time);
- it is only read with `a[i]`, written with `a[i] = v`, measured with `len`, looped over with `for`, or passed to
  functions that do the same;
- it is never written from inside `par for` (two threads setting neighbouring bits would share a byte), printed,
  pushed to, copied or reassigned.

C and Rust cannot do this for a `bool` array or a `Vec<bool>`: any code can take `&v[i]`, which must point at a
real byte. Bolt never hands out element addresses, so the choice is the compiler's to make. With 12.5 MB of flags
instead of 100 MB, the sieve runs in 0.38 s, against 0.62 s for C and 0.55 s to 0.83 s for Rust (its best time
varies between runs). A bit read costs a shift and a mask, and a bit write is branchless. `--safe` keeps its
bounds checks on packed arrays (they check the element index, not the word index).

To get the same in C you would write a bitset by hand; in Rust, by hand or with a crate such as `bitvec`.

## mandelbrot: from a tie to 5x faster

mandelbrot checks the 16 million points of a 4000×4000 grid to see which stay bounded for 100 iterations. Each
point runs a `while` loop that stops as soon as the point escapes, so every point loops a different number of
times. LLVM only vectorizes loops whose trip count is known when they start, so C, Rust and the old Bolt all
computed one point at a time. Each step of a point needs the result of the step before, so the CPU spent most of
its time waiting for the previous multiply or add to finish, with one of the 8 double-precision slots of its
512-bit vector registers in use.

Bolt now runs 16 neighbouring points at once, one per SIMD lane (two AVX-512 registers per variable on the test
machine). The `while` loop goes on while any lane still needs it. A lane whose point has escaped is masked off and
keeps its values. One instruction now advances 8 points instead of 1, and the two registers are independent, so
the CPU always has work while it waits for a result. Neighbouring points usually escape at about the same time,
so little work is wasted on finished lanes. Every lane performs exactly the operations of the plain loop in the
same order, so the output is bit-identical to C's and Rust's: 0.29 s against 1.52 s for C and 1.49 s for Rust, and 0.076 s
against 0.38 s for both with `par for` on 4 cores.

The compiler does this for any `for` loop whose body contains a data-dependent `while` and uses only numbers,
arithmetic, comparisons, `if` and `while` (the [guide](guide.md#automatic-loop-optimizations) lists the exact rules).
C and Rust can get the same speed from hand-written SIMD: AVX-512 intrinsics or GCC/clang vector extensions in
C, `std::simd` (nightly only) or the `wide` crate in Rust. The benchmark compares the same plain loop in all three
languages.
With gcc as the backend Bolt uses 8 lanes, because gcc compiles 16-lane code poorly.

## matmul: from a tie to 3x faster

matmul multiplies two 1000×1000 matrices with the cache-friendly `i`, `k`, `j` loop order. clang and rustc
vectorize the inner `j` loop, but every multiply-add in it loads `b[k*n + j]`, loads `c[i*n + j]` and stores it
back: three memory operations for two floating-point operations. The loop is limited by loads and stores, not by
arithmetic, and LLVM doesn't restructure loop nests to fix that unless asked.

Bolt now does unroll-and-jam. It runs 4 iterations of `i` together, then 4 of `k` inside them, so each pass of the
inner loop does a 4×4 block: 16 multiply-adds that share 4 loads of `b` and 4 values of `c`. Those `c` values are
loaded once into registers, updated 4 times and stored once. That is 16 multiply-adds per 12 memory operations
instead of 1 per 3, so the arithmetic units are kept busy.

The compiler only does this when a dependence test on the index expressions proves it changes nothing. Here each
element of `c` still receives its additions in exactly the original order (`k` ascending), so the output is
bit-identical to C's and Rust's. `a`, `b` and `c` are created in the same function, so Bolt knows they are different
arrays. For arrays received as parameters, which might be the same array, it compares their addresses at run time
and uses the plain loop if two overlap. `--safe` checks once before the nest that every index is in bounds, so the
fast version runs in safe mode too. Result: 0.094 s against 0.28 s for C and 0.29 s for Rust, and 0.060 s against
0.12 s for both with `par for`. matmul's times vary more than most between runs on this VM: across four runs Bolt
was 3.0x to 3.5x faster single-threaded and 1.95x to 2.3x faster with `par for`.

A C or Rust programmer can match this by blocking the loops by hand, and a BLAS library (OpenBLAS, or `faer` or `ndarray`
in Rust) is faster than all three for large matrices. Bolt's point is that the plain triple loop gets most of the way
there by itself.

## sort: a radix sort against qsort

The sort benchmark sorts 20 million random integers with each language's standard sort.

- **C's `qsort`** is a comparison sort that calls a comparison function through a pointer for every one of its
  hundreds of millions of comparisons. The compiler can't inline that call, so it takes 2.96 s.
- **Rust's `sort_unstable`** is a quicksort-based comparison sort with the comparison inlined: 0.505 s.
- **Bolt's `sort()`** is a least-significant-digit radix sort. It makes a histogram of each byte position,
  skips positions where every key has the same byte, and moves each element once per remaining byte: O(n), and no
  comparisons at all. That takes 0.45 s on one thread. On arrays this big it also runs on every core by itself, with
  per-block histograms and a parallel scatter: 0.24 s.

That is 6.5x faster than `qsort` on one thread (12x on all cores) and 1.1x faster than Rust (2x on all cores).
This compares standard libraries, not code generation. A radix sort written in C or Rust would be about as fast as
Bolt's, and C++'s `std::sort`, whose comparison is inlined, is far faster than `qsort`.

## Semantics that keep results identical to C and Rust

- Integer overflow wraps (`-fwrapv`), like Rust's release builds.
- Floating-point math is strict IEEE 754: FMA contraction is off (`-ffp-contract=off`), so `a * b + c` rounds
  exactly as written, as in Rust and in C built with the same flag. Pass `--fast-math` to allow FMA and reassociation.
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
  each iteration (an escape-time or convergence loop) free of array accesses, and put it in a small helper
  function if you like, so Bolt can run 16 iterations of the loop around it at once (item 11). The
  [guide](guide.md#automatic-loop-optimizations) lists the exact rules.
- For a fixed set of things (the planets of a simulation, the corners of a shape), build the array with a literal
  and don't `push` to it. Bolt then knows its length at compile time (see item 8 above).
- Try `--cc gcc`: for some programs gcc generates faster code than clang, and for others clang wins. Bolt's own
  optimizations work with both; its SIMD lanes are 8 wide with gcc instead of 16.
- Try `--fast-math` for float-heavy code that doesn't need bit-exact results.
- `bolt emit-c` shows exactly what Bolt generates.
