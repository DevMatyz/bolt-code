# The Bolt Language Guide

This guide covers the whole language. Every example in it compiles with the Bolt compiler in this repository.

- [1. Your first program](#1-your-first-program)
- [2. Comments](#2-comments)
- [3. Variables and constants](#3-variables-and-constants)
- [4. Types](#4-types)
- [5. Literals](#5-literals)
- [6. Operators](#6-operators)
- [7. Control flow](#7-control-flow)
- [8. Parallel loops (par for)](#8-parallel-loops-par-for)
- [9. Functions](#9-functions)
- [10. Structs](#10-structs)
- [11. Enums and match](#11-enums-and-match)
- [12. Arrays](#12-arrays)
- [13. Maps](#13-maps)
- [14. Strings](#14-strings)
- [15. Input and output](#15-input-and-output)
- [16. Modules (import)](#16-modules-import)
- [17. Calling C (extern fn)](#17-calling-c-extern-fn)
- [18. Errors, panics and safety](#18-errors-panics-and-safety)
- [19. Testing (bolt test)](#19-testing-bolt-test)
- [20. Memory model](#20-memory-model)
- [21. Grammar summary](#21-grammar-summary)

---

## 1. Your first program

```bolt
fn main() {
    println("Hello, Bolt!")
}
```

Save it as `hello.bt` and run it:

```sh
bolt run hello.bt
```

Every program needs a `fn main()`. `main` can also return an exit code: `fn main() -> i32 { return 0 }`.

Statements end at the end of a line. Semicolons are optional, but you need one to put several statements on one line:
`a += 1; b += 2`.

## 2. Comments

```bolt
// line comment
/* block comment,
   can span lines */
```

## 3. Variables and constants

```bolt
let x = 10            // immutable, type inferred (i64)
var count = 0         // mutable
var ratio: f64 = 0.5  // explicit type
var name: str         // var without a value starts at the zero value ("" here)
count += 1
```

- `let` bindings cannot be reassigned (and struct fields of a `let` value cannot be changed).
- `var` bindings can be reassigned.
- An inner block may shadow a name from an outer block. You cannot redeclare a name in the *same* block.

Top-level constants:

```bolt
const N = 1000                  // an untyped integer constant: usable as i64, u8, f64, ...
const PI: f64 = 3.141592653589793
const GREETING = "hello"
const AREA = PI * 2.0 * 2.0     // constants may use other constants
```

Constants are inlined at every use, so they cost nothing at runtime.

## 4. Types

| Type | Meaning |
|------|---------|
| `i8` `i16` `i32` `i64` | signed integers |
| `u8` `u16` `u32` `u64` | unsigned integers |
| `f32` `f64` | floating point numbers |
| `bool` | `true` / `false` |
| `str` | immutable UTF-8 byte string |
| `[T]` | growable array of `T` (e.g. `[i64]`, `[[f64]]`, `[Point]`) |
| `{K: V}` | hash map (keys: integer types, `bool` or `str`) |
| `Name` | a struct you declared |

Bolt never converts between numeric types silently. Use `as`:

```bolt
let a: i32 = 7
let b: i64 = a as i64 + 1
let avg = (sum as f64) / (n as f64)
let byte = 300 as u8          // 44: casts truncate/wrap like C and Rust
let flag = 1 as bool          // integer -> bool (non-zero is true)
let n = true as i64           // bool -> integer (1)
```

**Value vs reference.** Numbers, bools, strings and structs are *values*: assigning or passing them copies them.
Arrays and maps are *references*: assigning or passing them shares the same underlying data
(use `copy(arr)` for an independent array).

## 5. Literals

```bolt
42   1_000_000   0xFF   0b1010      // integers
3.14   1e9   2.5e-3                 // floats
'a'   '\n'                          // character (a u8 byte value)
"text\twith escapes\n"              // strings: \n \t \r \0 \\ \" \' \xNN
true   false
[1, 2, 3]      [0.0; 100]           // arrays (literal, fill)
{"a": 1, "b": 2}                    // maps
Point { x: 1.0, y: 2.0 }            // structs
```

Number literals are *untyped* until used. They adapt to the type around them:

```bolt
var b: u8 = 200
b += 100          // 100 is a u8 here; b wraps around to 44
let f: f32 = 1.5  // a f32 literal
let x = 5         // no context: defaults to i64 (and 1.5 defaults to f64)
```

The compiler rejects literals that do not fit: `let x: u8 = 300` is a compile error.

## 6. Operators

From lowest to highest precedence:

| Precedence | Operators | Notes |
|---|---|---|
| 1 | `\|\|` | logical or (short-circuit) |
| 2 | `&&` | logical and (short-circuit) |
| 3 | `==` `!=` `<` `<=` `>` `>=` | comparison; also works on `str` |
| 4 | `\|` | bitwise or |
| 5 | `^` | bitwise xor |
| 6 | `&` | bitwise and |
| 7 | `<<` `>>` | shifts |
| 8 | `+` `-` | `+` also concatenates strings |
| 9 | `*` `/` `%` | `%` on floats is `fmod` |
| 10 | `as` | cast |
| 11 | `-x` `!x` `~x` | negate, not (`!` on integers is bitwise not, same as `~`) |
| 12 | `f()` `a[i]` `a.b` `a.f()` | call, index, field, method call |

Unlike C, `&`, `|` and `^` bind *tighter* than comparisons, so `x & 1 == 0` means `(x & 1) == 0`.

Both operands of a binary operator must have the same type (after literal adaptation).
Integer arithmetic **wraps around** on overflow in every build mode. Integer division truncates toward zero.

Compound assignment: `=` `+=` `-=` `*=` `/=` `%=` `&=` `|=` `^=` `<<=` `>>=`. Use `s += "more"` to append to a string variable.

## 7. Control flow

```bolt
if x > 0 {
    println("positive")
} else if x == 0 {
    println("zero")
} else {
    println("negative")
}

while n > 1 { n /= 2 }

loop {                        // infinite loop
    if done() { break }
}

for i in 0..10 { }            // 0 to 9
for i in 0..=10 { }           // 0 to 10
for i in 0..100 step 5 { }    // 0, 5, 10, ... 95
for x in arr { }              // each element
for i, x in arr { }           // index and element
for k in map { }              // each key
for k, v in map { }           // key and value
for b in "text" { }           // each byte (u8)
for i, b in "text" { }        // index and byte
```

`break` and `continue` work in all loops. Range bounds are evaluated once, before the loop starts.
Loop variables are immutable. A range counts down only if you loop manually (`step` must be positive).

### `if` as a value

`if` also works as an expression. It then needs an `else`, and both branches must give the same type:

```bolt
let parity = if n % 2 == 0 { "even" } else { "odd" }
let sign = if x > 0 { 1 } else if x < 0 { -1 } else { 0 }
let fee = if vip {
    0.0
} else {
    let base = 2.5               // a block used as a value may hold statements;
    base + 0.1 * amount          // its last line is the value
}
```

### Automatic loop optimizations

You write plain loops; the compiler restructures two common shapes so they run faster. Neither changes what a
program prints, down to the last bit of every float, and neither needs any annotation.

**Several iterations at once (SIMD lanes).** LLVM can't vectorize a loop whose body runs a `while` loop that
stops at a different point in each iteration, like an escape-time fractal or an iterative solver:

```bolt
for px in 0..width {
    let cr = 3.0 * (px as f64) / (width as f64) - 2.0
    var zr = 0.0
    var zi = 0.0
    var i = 0
    while i < 100 && zr * zr + zi * zi <= 4.0 {
        let t = zr * zr - zi * zi + cr
        zi = 2.0 * zr * zi + ci
        zr = t
        i += 1
    }
    if i == 100 { inside += 1 }
}
```

Bolt runs 16 iterations of the `for` at once (8 when the C backend is gcc), one per SIMD lane. The `while` keeps
going as long as any lane still needs it, and lanes that are done keep their values. Each lane performs exactly
the operations the plain loop would, in the same order, so the results are identical. This applies to a `for`
over a range (or a `par for`, inside each thread's share of the range) when its body uses only:

- `i64`, `f64` and `bool` locals; `let`, assignment, `if` and `while`;
- arithmetic, comparisons, `sqrt`, `abs`, `min` and `max`; integer `/` and `%` only by a constant (`n % 2`,
  `n / 10`);
- calls of your own small functions written with the same pieces, which end in their only `return`. They are
  inlined for all lanes at once, and the `while` may be inside them;
- changes to outer variables only as integer sums (`count += 1`, `total -= x`) or running extremes
  (`best = max(best, x)`, `low = min(low, x)`).

Anything else (array accesses, `break`, `return` in the loop, casts from `f64` to `i64`, recursion) leaves the
loop as it is. It made the mandelbrot benchmark 5x faster than C and Rust, and the collatz benchmark, whose
`while` is in a helper function, 1.6x faster.

**Interleaving loops in a nest (unroll-and-jam).** In a nest like matrix multiplication, each pass of the inner
loop reads a whole row of `b` but uses each value only once:

```bolt
for i in 0..n {
    for k in 0..n {
        let aik = a[i * n + k]
        for j in 0..n { c[i * n + j] += aik * b[k * n + j] }
    }
}
```

When the compiler can prove from the indexes that four consecutive iterations of an outer loop touch different
elements (or the same elements in the same order), it runs them together: `i` and `k` each advance by 4 and the
inner loop does a 4x4 block of the work, so every value loaded from memory is used four times. Updates of the same
`c` element are kept in registers and stored once. The proof needs indexes built from loop variables with `+`,
`-` and `*`. Arrays passed in as parameters might be the same array, so Bolt checks that at run time and falls
back to the plain loop if they are; for arrays created in the function it knows. Iterations left over at the end
run as plain code. With `--safe`, Bolt checks once that every index in the nest is in bounds and otherwise runs
the fully checked loop, so a panic still happens at the same point. This works in `par for` too. It made the
matmul benchmark 3x faster than Rust.

`bolt emit-c` shows the result. A loop with an explicit `step` (even `step 1`) is always left as written, which
is handy for timing the plain version.

## 8. Parallel loops (par for)

Put `par` in front of a range loop to run its iterations on every CPU core:

```bolt
var results = [0.0; n]
par for i in 0..n {
    results[i] = simulate(i)      // each iteration writes its own slot
}
```

On a machine with N cores this runs up to N times faster. Iterations are handed out in chunks
from a shared counter, so uneven work (some iterations much slower than others) still balances well.

**Reductions.** An outer variable updated with one of these forms becomes a *reduction*. Each thread
accumulates privately, and the totals are combined when the loop ends:

```bolt
var total = 0.0
var count = 0
var best = 0
par for i in 0..n {
    let score = evaluate(i)
    total += score                // sum (also -=)
    if score > 0.5 { count += 1 }
    best = max(best, i)           // also min(...)
}
println(total, " ", count, " ", best)    // ready after the loop
```

Supported reductions: `+=` `-=` `*=` `&=` `|=` `^=`, `x = max(x, value)` and `x = min(x, value)`, on number variables.
A reduction variable can't be *read* inside the loop, because its value there would be only one thread's partial result.

**Data-race protection.** The compiler rejects code that would let iterations fight over shared data:

| Inside `par for` | |
|---|---|
| read any outer variable, array, map or struct | ✅ |
| write `array[i] = ...` (each iteration should use its own index) | ✅ |
| reductions as above | ✅ |
| assign an outer variable (`last = i`) | ❌ compile error: data race |
| `push` / `pop` / `clear` / `sort` / `free` on an outer array, or insert into an outer map | ❌ compile error |
| `break` / `return` | ❌ iterations run in parallel; `continue` is fine |

Bolt checks what it can see in the loop body. Writing the *same* array index from different iterations,
or mutating shared data inside a function you call, is your responsibility.

**Details:**
- Only integer ranges are supported (`a..b` or `a..=b`, without `step`).
- Variables declared inside the body are private to each iteration.
- A `par for` inside another `par for` runs its inner loop sequentially on the current thread.
- The thread pool starts on first use and is reused, so `par for` inside a hot loop is cheap.
  Each `par for` still has a small fixed cost (a few microseconds), so parallelize loops that do real work.
- Float reductions add numbers in a different order than a sequential loop, so the last digits can differ
  from run to run. Integer results are always exact.
- `print` inside a `par for` works, but output from different iterations can interleave.
- `rand()` uses a separate generator in each thread.
- Set the environment variable `BOLT_THREADS=n` to choose the number of threads (default: all cores).
  `threads()` returns the number in use.

## 9. Functions

```bolt
fn add(a: i64, b: i64) -> i64 {
    return a + b
}

fn greet(name: str) {             // no return type = returns nothing
    println("hi ", name)
}

fn normalize(var v: Vec2) -> Vec2 {   // `var` parameter: a mutable local copy
    let l = sqrt(v.x * v.x + v.y * v.y)
    v.x /= l
    v.y /= l
    return v
}
```

- Functions can be declared in any order, and they can be recursive.
  A small function that calls itself is inlined into itself once, so LLVM sees two levels of the recursion
  at a time and can merge calls that repeat. This is why the `fib` benchmark runs 34x faster than in C: it makes
  far fewer calls ([details](performance.md#fib-34x-faster-than-c-by-making-fewer-calls)).
- Parameters are immutable unless marked `var`.
- A function with a return type must return a value on every path. The compiler checks this.
- **Method syntax:** `a.f(b, c)` is just `f(a, b, c)`. It works with your own functions and with builtins:

```bolt
let d = p.dist()            // same as dist(p)
xs.push(4)                  // same as push(xs, 4)
let u = name.trim().upper() // same as upper(trim(name))
```

There are no overloads, generics or closures. Every function has exactly one signature.

## 10. Structs

```bolt
struct Point { x: f64, y: f64 }

struct Player {
    name: str
    pos: Point          // structs can contain structs (by value)
    scores: [i64]       // ...and arrays or maps (by reference)
}

fn main() {
    var p = Player { name: "ann", pos: Point { x: 1.0, y: 2.0 } }
    p.pos.x += 1.5
    p.scores.push(10)   // omitted fields start at their zero value: an empty array here
    println(p)          // Player { name: "ann", pos: Point { x: 2.5, y: 2.0 }, scores: [10] }
}
```

- Struct literals must name their fields: `Point { x: 1.0, y: 2.0 }`. Omitted fields are zero/empty.
- Structs are values: `let q = p` copies `p`.
- To change a struct inside a function, either take it as `var` and return it, or keep it in an array
  (arrays are references, so `pts[i].x = 5.0` changes the caller's data).
- `println` prints structs, arrays and maps automatically.
- A struct cannot contain itself by value. Use an array field for tree-like data, or store indices.

Inside an `if`/`while`/`for` header, put a struct literal in parentheses: `if (Point { x: 1.0, y: 2.0 }).x > 0.0 { }`. This is the same rule Rust has.

## 11. Enums and match

An `enum` is a type whose value is one of several *variants*. A variant can hold values:

```bolt
enum Color { Red, Green, Blue }

enum Shape {
    Circle(f64),             // radius
    Rect(f64, f64),          // width, height
    Empty,
}

let c = Color.Green
let s = Shape.Rect(2.0, 3.0)
println(c, " ", s)           // Green Rect(2.0, 3.0)
```

`match` picks the first arm whose pattern fits, and binds the values inside variants to names:

```bolt
fn area(s: Shape) -> f64 {
    match s {
        Circle(r) => return 3.14159 * r * r
        Rect(w, h) => return w * h
        Empty => return 0.0
    }
}
```

The compiler checks that a `match` on an enum handles every variant. Forgetting one is a compile error, and so is
a typo in a variant name. Use `_ => ...` to handle "everything else".

`match` works on numbers, characters, strings and bools too. These are the patterns:

| Pattern | Matches |
|---|---|
| `Circle(r)`, `Rect(w, _)`, `Shape.Empty` | a variant; names bind its values, `_` ignores one |
| `Rect(1.0, h)` | patterns nest: here width must be 1.0 |
| `42`, `-1`, `'a'`, `"stop"`, `true` | an exact value |
| `1..=9`, `'a'..='z'`, `0..10` | a range (inclusive with `..=`) |
| `1 \| 2 \| 3` | any of several patterns |
| `MAX` | a constant's value |
| `x` | anything, and binds it to `x` |
| `_` | anything |

An arm can add a condition with `if`. Arms can be one statement or a `{ block }`, separated by new lines or commas:

```bolt
match n {
    0 => println("zero")
    x if x < 0 => println(f"negative: {x}")
    1..=9 => println("one digit")
    _ => {
        println("big")
        count += 1
    }
}
```

`match` is also an expression. Then it must cover every case, and the arms are values:

```bolt
let label = match code { 200 => "ok", 404 => "not found", _ => "error" }
let kind = match ch { 'a'..='z' | 'A'..='Z' => "letter", '0'..='9' => "digit", _ => "other" }
```

Enums are values, like structs: they are copied on assignment and can be stored in arrays, maps and structs.
Enums whose variants hold no values can be compared with `==` and `!=`. For the others, use `match`.
A variant can hold an array of its own enum, which gives you trees:

```bolt
enum Json { Num(f64), Str(str), List([Json]) }
let doc = Json.List([Json.Num(1.0), Json.Str("two")])
```

## 12. Arrays

```bolt
var xs = [1, 2, 3]            // [i64]
var zeros = [0.0; 1000]       // 1000 zeros (very fast: uses zeroed memory)
var grid = [[0; 10]; 10]      // 10 independent rows of 10 zeros
var names: [str] = []         // empty arrays need a type
xs.push(4)
xs[0] = 100
let n = len(xs)
let last_item = xs.pop()
```

| Operation | Description |
|---|---|
| `[a, b, c]` | array literal |
| `[v; n]` | array of `n` copies of `v` (an expression like `[0; m]` is evaluated once *per element*) |
| `a[i]` / `a[i] = v` | read / write element `i` (0-based) |
| `len(a)` | number of elements |
| `push(a, v)` | append (amortized O(1)) |
| `pop(a)` | remove and return the last element (panics if empty) |
| `last(a)` | return the last element (panics if empty) |
| `copy(a)` | independent copy |
| `clear(a)` | remove all elements (keeps capacity) |
| `reverse(a)` | reverse in place |
| `sort(a)` | sort ascending in place (numbers: O(n) radix sort, parallel on big arrays; strings: quicksort) |
| `free(a)` | release the memory now (do not use `a` afterwards) |

Note: `[row; n]` where `row` is an *existing array variable* puts the same `row` reference in every slot.
Write `[[0; m]; n]` to get distinct rows.

Bounds checking: in the default (fast) build, an out-of-range index is undefined behavior, as in C.
Build or run with `--safe` to make it panic with a message instead. Use `--safe` while developing.

### Fixed-length arrays (automatic)

You never declare an array's length in its type, but the compiler often works it out. It treats an array as
**fixed-length** when it is created by a literal (`[a, b, c]`, or `[v; N]` where `N` is a number or a `const`)
and is only ever indexed, measured with `len`, iterated, sorted, reversed, copied, printed, or passed to
functions that do the same. Nothing can then change its size, so the compiler:

- turns `len(a)` into a constant;
- fully unrolls loops over it with 16 or fewer iterations (`for i in 0..len(a)`, `for x in a`);
- inlines small functions that receive it, when every call passes the same length;
- stores it on the stack instead of the heap, when it has 64 or fewer elements.

```bolt
fn advance(bodies: [Body], dt: f64) {          // called only with the 5-body array below:
    for i in 0..len(bodies) { ... }             // len(bodies) is 5, so this loop is unrolled
}

fn main() {
    var bodies = [Body { ... }, ..., Body { ... }]   // 5 bodies, on the stack
    for step in 0..1000 { advance(bodies, 0.01) }    // advance is inlined here
}
```

This is automatic and never changes what a program does. If an array is pushed to, popped, cleared, freed,
assigned to another variable, stored in a struct or another array, returned, reassigned, or passed to an
`extern fn`, it is an ordinary array. That is why this works for simulations with a fixed set of objects
(this optimization made the nbody benchmark 1.6x faster, tying it with Rust).

### Packed bool arrays (automatic)

A `[bool]` made with `[false; n]` or `[true; n]` is stored as **bits**, 8 per byte, when the compiler can prove
nothing can tell the difference. That holds when the array is only indexed (`a[i]`, `a[i] = v`), measured with
`len`, iterated, or passed to functions that do the same. Bolt never gives out the address of an element, so it
is free to choose this layout. Rust and C++ have to use a whole byte per `bool`.

An array that is printed, pushed to, copied, sorted, or written inside a `par for` stays one byte per element.
(Threads writing neighbouring bits of the same word would race.) Packing makes big flag arrays 8 times
smaller, so far more of them fit in the CPU cache: the sieve benchmark runs 1.6x to 2.2x faster than Rust's because of it.

## 13. Maps

```bolt
var ages: {str: i64} = {}
ages["ann"] = 31
ages["bob"] = 40
ages["ann"] += 1                 // missing keys start at the zero value, so counting is easy
let a = ages["ann"]              // reading a missing key returns the zero value (0, "", false, ...)
if has(ages, "zed") { }
remove(ages, "bob")
for name, age in ages { println(name, " is ", age) }
let squares = {1: 1, 2: 4, 3: 9} // {i64: i64}
```

| Operation | Description |
|---|---|
| `m[k]` | value for `k`, or the zero value if `k` is missing |
| `m[k] = v`, `m[k] += v` | insert or update |
| `has(m, k)` | is `k` present? |
| `remove(m, k)` | delete `k`, returns whether it was present |
| `len(m)` | number of entries |
| `keys(m)` / `values(m)` | arrays of keys / values |
| `free(m)` | release the memory now |

Keys may be any integer type, `bool` or `str`. Iteration order is unspecified.
Maps are open-addressing hash tables that check 8 slots at a time, and they are fast. See
[performance.md](performance.md#hash-maps-faster-than-c-and-rust).

## 14. Strings

`str` is an immutable sequence of bytes (UTF-8 by convention). Strings are cheap to copy and to slice:
`substr` and `trim` do not copy.

```bolt
let s = "Hello, " + "World"      // concatenation
let n = len(s)                    // length in bytes
let b = s[0]                      // a byte (u8): 72
let w = substr(s, 7, 12)          // "World" (start inclusive, end exclusive)
if s == "Hello, World" { }        // == != < <= > >= compare contents
var out = ""
out += "line\n"                   // append: amortized O(1), fine in long loops
let msg = "n = " + to_str(42)
let v = parse_i64("123")
```

See the [standard library reference](reference.md#strings) for `find`, `split`, `join`, `trim`, `upper`, `lower`,
`starts_with`, `ends_with`, `repeat`, `chr`, `to_str`, `parse_i64` and `parse_f64`.

### f-strings

Put `f` before a string to insert values with `{expression}`:

```bolt
let name = "Ada"
let score = 97.256
println(f"{name} scored {score:.1} points")       // Ada scored 97.3 points
println(f"{len(name)} letters, {{braces}}")       // 3 letters, {braces}
println(f"{[1, 2, 3]} {Color.Red}")               // [1, 2, 3] Red: any value works
```

After a `:` you can give a format:

| Format | Meaning | Example | Result |
|---|---|---|---|
| `:.N` | N decimals (floats) | `f"{3.14159:.2}"` | `3.14` |
| `:e`, `:.Ne` | scientific notation | `f"{1234.5:.2e}"` | `1.23e+03` |
| `:N` | at least N wide (numbers right-aligned, the rest left) | `f"[{42:5}]"` | `[   42]` |
| `:<N` `:>N` `:^N` | align left / right / center | `f"[{"ab":^6}]"` | `[  ab  ]` |
| `:*^N` | fill with a character | `f"{"ab":*^6}"` | `**ab**` |
| `:0N` | pad a number with zeros | `f"{7:03}"` | `007` |
| `:x` `:X` `:b` `:o` | hex, HEX, binary, octal (integers) | `f"{255:x} {5:b}"` | `ff 101` |

Formats combine: `{price:>10.2}` is right-aligned in 10 columns with 2 decimals. `to_str(x)` turns *any* value into
the text `println` would print for it, including arrays, maps, structs and enums.

## 15. Input and output

```bolt
print("no newline ", 42, " ", 3.5, " ", true)
println("with newline: ", [1, 2, 3])
eprintln("to stderr")             // eprintln takes strings

let line = read_line()            // one line from stdin, without the newline
if eof() { }                      // true once read_line() hit end of input

let text = read_file("data.txt")
write_file("out.txt", text)
let argv = args()                 // [str]: argv[0] is the program name
```

`print` and `println` take any number of arguments of any type and print them back to back.
Floats print in the shortest form that reads back exactly (`0.1`, `2.0`, `1e+21`).

For environment variables, shell commands, TCP sockets, JSON and HTTP, see the
[standard library reference](reference.md#system) and [Building real programs](apps.md).

## 16. Modules (import)

```bolt
// geometry.bt
struct Vec2 { x: f64, y: f64 }
fn length(v: Vec2) -> f64 { return sqrt(v.x * v.x + v.y * v.y) }

// main.bt
import "geometry"        // or "geometry.bt"; resolved relative to this file

fn main() { println(Vec2 { x: 3.0, y: 4.0 }.length()) }
```

An import brings every declaration of the imported file into one shared global namespace.
Each file is included once, even if several files import it. If the file isn't found next to the
importing file, Bolt also looks in the `lib/` folder of the Bolt installation.

## 17. Calling C (extern fn)

You can call any C function by declaring its signature:

```bolt
extern fn cbrt(x: f64) -> f64       // libm is always linked
extern fn getpid() -> i32           // libc

fn main() { println(cbrt(8.0), " ", getpid()) }
```

Map C types to Bolt types: `int`→`i32`, `long`/`int64_t`→`i64`, `double`→`f64`, `float`→`f32`,
`unsigned char`→`u8`, and so on. For other libraries, pass `-l<name>` to `bolt build` or `bolt run`.
Passing pointers is not supported. Extern functions are for numeric and simple C APIs.

## 18. Errors, panics and safety

**Compile errors** point to the exact line and column:

```
app.bt:3:5: error: cannot assign to 'x': it was declared with 'let' (use 'var' to make it mutable)
    3 |     x = 2
      |     ^
```

**Panics** stop the program with exit code 101 and the source line:

```bolt
assert(len(xs) > 0, "xs must not be empty")
panic("unreachable state")
exit(3)                                   // exit immediately with a status code
```

Runtime errors such as `pop()` on an empty array, `parse_i64("abc")`, out-of-range `substr` and missing files
always panic.

**Build modes:**

| | default (fast) | `--safe` |
|---|---|---|
| array/string index out of range | undefined behavior | panic with index, length and line |
| integer division by zero | undefined behavior (usually a crash) | panic |
| integer overflow | wraps | wraps |
| speed | fastest | close to the default: in simple `for` loops the bounds of every `a[i]`, `a[base + i]` are checked once, before the loop |

The default build is like C, and `--safe` is like Rust. Develop and test with `--safe`, and ship the default build when you need
the last bit of speed.

How `--safe` stays fast: for an innermost `for i in a..b` loop that indexes arrays with `i`, `base + i` or `i - c`,
Bolt checks the first and last index once before the loop. If both are in bounds, it runs an unchecked copy of the
loop. If not, it runs the fully checked loop, so the panic still happens at exactly the same iteration, after the
same output.

## 19. Testing (bolt test)

Write functions whose names start with `test_` and check things with `assert`. `bolt test` runs each of them:

```bolt
fn add(a: i64, b: i64) -> i64 { return a + b }

fn test_add() {
    assert(add(2, 3) == 5)
    assert(add(-1, 1) == 0, "adding opposites gives zero")
}
```

```
$ bolt test math.bt
running 1 test
test test_add ... ok (0.3 ms)

1 passed, 0 failed
```

- Every test runs in its own process, so a panic (failed `assert`, index out of range, ...) fails only that test.
- Tests are built with `--safe`, so bounds and division errors are caught.
- A test's output is hidden when it passes and shown under the failure when it fails.
- `bolt test file.bt word` runs only the tests whose names contain `word`.
- The exit code is 0 only if every test passed, which suits CI.
- Tests can live in the same file as `main` (which `bolt test` ignores) or in a separate file that `import`s the code.

## 20. Memory model

Bolt has no garbage collector and no runtime. Arrays, maps and strings built at runtime live on the heap
(except small [fixed-length arrays](#fixed-length-arrays-automatic), which the compiler puts on the stack):

- Memory is released when the program exits. For command-line tools, batch jobs, solvers and simulations,
  you usually never need to think about it.
- For long-running programs, release big arrays and maps you no longer need with `free(x)`.
- Strings live in a fast per-thread arena and are never freed individually. Building strings is cheap:
  creating one is a pointer bump, appending to the string you built most recently (`s += x`) extends it in
  place, and joining two strings that sit next to each other in memory copies nothing. Programs that create
  huge numbers of strings over a long time keep that memory until they exit.

## 21. Grammar summary

```
program    := decl*
decl       := 'fn' NAME '(' params? ')' ('->' type)? block
            | 'struct' NAME '{' (NAME ':' type ','?)* '}'
            | 'enum' NAME '{' (NAME ('(' type (',' type)* ')')? ','?)* '}'
            | 'const' NAME (':' type)? '=' expr
            | 'extern' 'fn' NAME '(' params? ')' ('->' type)?
            | 'import' STRING
params     := 'var'? NAME ':' type (',' 'var'? NAME ':' type)*
type       := NAME | '[' type ']' | '{' type ':' type '}'
block      := '{' stmt* '}'
stmt       := ('let' | 'var') NAME (':' type)? ('=' expr)?
            | 'if' expr block ('else' (if-stmt | block))?
            | 'while' expr block
            | 'loop' block
            | 'for' NAME (',' NAME)? 'in' (expr ('..' | '..=') expr ('step' expr)? | expr) block
            | 'par' 'for' NAME 'in' expr ('..' | '..=') expr block
            | 'match' expr '{' (pattern ('if' expr)? '=>' stmt ','?)* '}'
            | 'return' expr? | 'break' | 'continue'
            | block
            | expr (ASSIGN_OP expr)?
expr       := binary expression with the precedence table in section 6
primary    := INT | FLOAT | CHAR | STRING | 'f' STRING | 'true' | 'false' | NAME | NAME '(' args ')'
            | NAME '{' fields '}' | '(' expr ')' | '[' args ']' | '[' expr ';' expr ']' | '{' pairs '}'
            | NAME '.' NAME ('(' args ')')?                        (enum variant)
            | 'if' expr value ('else' 'if' expr value)* 'else' value
            | 'match' expr '{' (pattern ('if' expr)? '=>' (expr | value) ','?)* '}'
value      := '{' stmt* expr '}'
pattern    := pat ('|' pat)*
pat        := '_' | NAME | literal | literal ('..' | '..=') literal | (NAME '.')? NAME ('(' pattern (',' pattern)* ')')?
postfix    := primary ( '(' args ')' | '[' expr ']' | '.' NAME | '.' NAME '(' args ')' | 'as' type )*
```

Keywords: `fn let var const struct if else while for in loop par return break continue true false as extern import`.
`step` is only special inside a `for` range.
