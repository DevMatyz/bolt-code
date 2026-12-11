# Bolt Standard Library Reference

All of these are built in. You don't need to import anything. Each one can also be called with method syntax:
`len(xs)` and `xs.len()` mean the same thing.

Signature notation: `T` is any element type, `K`/`V` are map key/value types, and `num` is any numeric type.

- [Output](#output) · [Input & files](#input--files) · [Arrays](#arrays) · [Maps](#maps) · [Strings](#strings)
- [Conversions](#conversions) · [Math](#math) · [Random](#random) · [Time](#time) · [Parallelism](#parallelism) · [Program control](#program-control)

---

## Output

| Function | Description |
|---|---|
| `print(args...)` | Print every argument with no separator and no newline. Any type is accepted: numbers, bools, strings, arrays, maps, structs, enums. |
| `println(args...)` | Same as `print`, then a newline. `println()` prints just a newline. |
| `eprintln(args: str...)` | Print strings to standard error, then a newline. |

Formatting rules: integers print in decimal. Floats print in the shortest form that reads back exactly and always
include a `.` or an exponent (`2.0`, `0.1`, `1e+21`, `NaN`, `inf`). Arrays print as `[1, 2]`, maps as
`{"a": 1}`, structs as `Point { x: 1.0, y: 2.0 }`, enums as `Red` or `Rect(2.0, 3.0)`. Strings nested inside
arrays, maps, structs and enums are quoted.

For formatted text (decimals, widths, alignment, hex), use an f-string: `println(f"{x:.2} {name:<10}")`. The
format codes are listed in the [guide's f-string section](guide.md#f-strings).

## Input & files

| Function | Returns | Description |
|---|---|---|
| `read_line()` | `str` | Next line of stdin without its trailing newline. At end of input it returns `""` and sets `eof()`. |
| `eof()` | `bool` | True once `read_line()` has reached the end of input. |
| `read_file(path: str)` | `str` | Whole file contents. Panics if the file cannot be opened. |
| `write_file(path: str, data: str)` | — | Create or overwrite a file. Panics if the file cannot be opened. |
| `args()` | `[str]` | Command-line arguments. `args()[0]` is the program name. |

Reading every line of stdin:

```bolt
loop {
    let line = read_line()
    if eof() { break }
    println(len(line))
}
```

## Arrays

| Function | Returns | Description |
|---|---|---|
| `len(a: [T])` | `i64` | Number of elements. |
| `push(a: [T], v: T)` | — | Append `v`. Amortized O(1). |
| `pop(a: [T])` | `T` | Remove and return the last element. Panics if empty. |
| `last(a: [T])` | `T` | Last element. Panics if empty. |
| `copy(a: [T])` | `[T]` | Shallow copy (nested arrays are still shared). |
| `clear(a: [T])` | — | Set the length to 0 and keep the memory. |
| `reverse(a: [T])` | — | Reverse in place. |
| `sort(a: [T])` | — | Sort ascending in place. `T` must be a number type or `str`. Numbers use an O(n) radix sort (stable) that runs on all cores for arrays of 262,144+ elements. Strings use quicksort. |
| `free(a: [T])` | — | Release the array's memory immediately. |

## Maps

| Function | Returns | Description |
|---|---|---|
| `m[k]` | `V` | The value for `k`, or the zero value of `V` if absent. It does not insert. |
| `m[k] = v` | — | Insert or overwrite. Compound forms like `m[k] += 1` work and start from zero. |
| `len(m: {K: V})` | `i64` | Number of entries. |
| `has(m: {K: V}, k: K)` | `bool` | Whether `k` is present. |
| `remove(m: {K: V}, k: K)` | `bool` | Delete `k`. Returns whether it was present. |
| `keys(m: {K: V})` | `[K]` | All keys (unspecified order). |
| `values(m: {K: V})` | `[V]` | All values (same order as `keys`). |
| `free(m: {K: V})` | — | Release the map's memory immediately. |

## Strings

All string functions return new strings or views. The input is never modified.

| Function | Returns | Description |
|---|---|---|
| `len(s: str)` | `i64` | Length in bytes. |
| `s[i]` | `u8` | Byte at index `i`. |
| `a + b` | `str` | Concatenation. |
| `==` `!=` `<` `<=` `>` `>=` | `bool` | Byte-wise comparison. |
| `substr(s: str, start: i64, end: i64)` | `str` | Bytes `start..end` (end exclusive). Panics if out of range. Does not copy. |
| `find(s: str, sub: str)` | `i64` | Index of the first occurrence of `sub`, or `-1`. |
| `starts_with(s: str, p: str)` | `bool` | |
| `ends_with(s: str, p: str)` | `bool` | |
| `trim(s: str)` | `str` | Remove leading and trailing spaces, tabs and newlines. Does not copy. |
| `upper(s: str)` / `lower(s: str)` | `str` | ASCII case conversion. |
| `repeat(s: str, n: i64)` | `str` | `s` repeated `n` times. |
| `split(s: str, sep: str)` | `[str]` | Split on every occurrence of `sep` (`sep` must not be empty). |
| `join(parts: [str], sep: str)` | `str` | Join with `sep` between parts. |
| `chr(b: u8)` | `str` | One-byte string, for example `chr('A' + 1)` gives `"B"`. |

## Conversions

| Function | Returns | Description |
|---|---|---|
| `x as T` | `T` | Numeric conversion (truncating, wrapping, int↔float), plus `bool`↔integer. |
| `to_str(x)` | `str` | Any value to the text `print` would produce: numbers, bools, arrays, maps, structs, enums. |
| `parse_i64(s: str)` | `i64` | Parse a decimal integer (surrounding whitespace allowed). Panics if invalid. |
| `parse_f64(s: str)` | `f64` | Parse a float. Panics if invalid. |

## Math

| Function | Description |
|---|---|
| `sqrt` `sin` `cos` `tan` `asin` `acos` `atan` `exp` `log` `log2` `log10` `floor` `ceil` `round` `trunc` | One float argument. They return `f64`, or `f32` for an `f32` argument. |
| `pow(x, y)` `atan2(y, x)` `hypot(x, y)` | Two `f64` arguments, returning `f64`. |
| `abs(x: num)` | Absolute value, same type as `x`. |
| `min(a: num, b: num)` / `max(a: num, b: num)` | Smaller / larger of two values of the same type. |

Any other C math function is one `extern fn` away (see the guide, section 17).

## Random

Fast xorshift64* generator, one per thread. It is **not** cryptographically secure.

| Function | Returns | Description |
|---|---|---|
| `seed(s: u64)` | — | Set the seed (the default seed is fixed, so runs are reproducible). Use `seed(clock_ns() as u64)` for varying runs. |
| `rand()` | `u64` | Uniform random 64-bit number. |
| `rand_f64()` | `f64` | Uniform in `[0, 1)`. |
| `rand_int(lo: i64, hi: i64)` | `i64` | Uniform in `[lo, hi)`. |

## Time

| Function | Returns | Description |
|---|---|---|
| `clock_ns()` | `i64` | Monotonic clock in nanoseconds. Use differences for timing. |

## Parallelism

| Function | Returns | Description |
|---|---|---|
| `threads()` | `i64` | Number of threads `par for` uses (all cores, or `$BOLT_THREADS`). |

`par for` is a statement, not a function. See the [guide, section 8](guide.md#8-parallel-loops-par-for).

```bolt
let t0 = clock_ns()
work()
println("took ", (clock_ns() - t0) as f64 / 1e6, " ms")
```

## Program control

| Function | Description |
|---|---|
| `assert(cond: bool)` / `assert(cond, msg: str)` | Panic if `cond` is false. Always checked, in every build mode. `bolt test` runs functions named `test_...` that use it ([guide](guide.md#19-testing-bolt-test)). |
| `panic(msg: str)` | Print `panic (line N): msg` to stderr and exit with status 101. |
| `exit(code: i64)` | Flush output and exit immediately. |
