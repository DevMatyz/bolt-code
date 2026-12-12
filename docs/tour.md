# Bolt in 10 minutes

A quick walk through the language. Each example is a complete program: save it as `app.bt` and run
`bolt run app.bt`. The comments show what it prints.

**Contents:** [Install](#install) · [Hello](#1-hello) · [Variables](#2-variables-and-types) ·
[Control flow](#3-control-flow) · [Functions](#4-functions) · [Arrays and maps](#5-arrays-and-maps) ·
[Strings](#6-strings) · [Structs and enums](#7-structs-and-enums) · [Every core](#8-every-core-par-for) ·
[Files and the web](#9-files-the-system-and-the-web) · [Tests](#10-tests) · [Next steps](#next-steps)

## Install

You need **Python 3.8+** and a C compiler. If you don't have clang or gcc, `python3 -m pip install ziglang`
installs one (it works everywhere, including Windows).

```sh
git clone https://github.com/DevMatyz/bolt-code.git
cd bolt-code
./install.sh                                      # Linux / macOS
powershell -ExecutionPolicy Bypass -File install.ps1   # Windows
```

## 1. Hello

```bolt
fn main() {
    println("Hello, Bolt!")      // Hello, Bolt!
}
```

## 2. Variables and types

`let` makes a constant, `var` a variable. Types are inferred, or written after a `:`.

```bolt
fn main() {
    let name = "Bolt"            // str
    var count = 3                // i64
    count += 1
    let ratio: f64 = 0.75
    let big: u64 = 1 << 40
    println(name, " ", count, " ", ratio, " ", big)   // Bolt 4 0.75 1099511627776
    println(f"{name:>6}|{ratio:.1}|{count:03}")        //   Bolt|0.8|004
}
```

## 3. Control flow

```bolt
fn main() {
    for i in 1..=15 {
        if i % 15 == 0 { print("FizzBuzz ") }
        else if i % 3 == 0 { print("Fizz ") }
        else if i % 5 == 0 { print("Buzz ") }
        else { print(i, " ") }
    }
    println()

    var n = 27
    var steps = 0
    while n != 1 {
        n = if n % 2 == 0 { n / 2 } else { 3 * n + 1 }
        steps += 1
    }
    println("27 reaches 1 in ", steps, " steps")       // 27 reaches 1 in 111 steps
}
```

## 4. Functions

```bolt
fn gcd(a: i64, b: i64) -> i64 {
    if b == 0 { return a }
    return gcd(b, a % b)
}

fn main() {
    println(gcd(84, 36))          // 12
    println(84.gcd(36))           // 12: method syntax works for any function
}
```

## 5. Arrays and maps

```bolt
fn main() {
    var xs = [5, 3, 9, 1]
    xs.push(7)
    sort(xs)
    println(xs, " len=", len(xs))                  // [1, 3, 5, 7, 9] len=5

    var total = 0
    for i, x in xs { total += i * x }
    println(total)                                 // 70

    var ages: {str: i64} = {}
    ages["ann"] = 31
    ages["bob"] = 40
    ages["ann"] += 1                               // missing keys start at 0
    println(ages["ann"], " ", has(ages, "zed"))    // 32 false
}
```

## 6. Strings

```bolt
fn main() {
    let s = "  The quick brown fox  "
    let words = split(trim(s), " ")
    println(len(words), " words, first is ", words[0])   // 4 words, first is The
    println(upper(words[1]) + "!")                       // QUICK!
    println(join(words, "-"))                            // The-quick-brown-fox
    println(find(s, "fox"))                              // 18
}
```

## 7. Structs and enums

```bolt
struct Point { x: f64, y: f64 }

fn dist(p: Point) -> f64 { return sqrt(p.x * p.x + p.y * p.y) }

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
    let p = Point { x: 3.0, y: 4.0 }
    println(p, " is ", p.dist(), " from the origin")   // Point { x: 3.0, y: 4.0 } is 5.0 from the origin
    for s in [Shape.Circle(1.0), Shape.Rect(2.0, 3.5)] {
        println(f"{s:<12} area {area(s):.2}")           // Circle(1.0)  area 3.14
    }                                                   // Rect(2.0, 3.5) area 7.00
}
```

## 8. Every core: par for

Put `par` in front of a `for` loop whose iterations are independent. `+=` into an outer variable becomes a safe
parallel sum; the compiler rejects loops that would race.

```bolt
fn main() {
    var hits = 0
    par for i in 0..10_000_000 {
        if i * i % 7 == 1 { hits += 1 }
    }
    println(hits)                 // 2857143
}
```

For work that isn't a loop, `spawn` runs a function on a background thread and `join` waits for its result.
Threads talk through typed channels; `for v in c` reads until the channel is closed. Memory is garbage
collected, across all threads.

```bolt
fn count_primes(lo: i64, hi: i64) -> i64 {
    var n = 0
    for x in lo..hi {
        var p = x > 1
        var d = 2
        while d * d <= x {
            if x % d == 0 { p = false; break }
            d += 1
        }
        if p { n += 1 }
    }
    return n
}

fn producer(c: chan[str]) {
    for i in 0..3 { send(c, f"job {i}") }
    close(c)
}

fn main() {
    let t = spawn count_primes(0, 100_000)    // runs in the background
    let jobs: chan[str] = channel()
    spawn producer(jobs)
    for j in jobs { println(j) }              // job 0, job 1, job 2
    println(join(t))                          // 9592
}
```

## 9. Files, the system and the web

```bolt
import "json"

fn main() {
    write_file("note.txt", "remember the milk")
    println(read_file("note.txt"))                 // remember the milk
    remove_file("note.txt")
    println(os_name() != "")                       // true

    let user = "{\"name\": \"ann\", \"langs\": [\"bolt\", \"c\"]}"
    println(json_str(json_get(user, "name")))      // ann
    println(len(json_items(json_get(user, "langs"))))   // 2
}
```

The `http` module adds `http_get("https://...")` and a small web server toolkit, and `ws_connect` opens a
WebSocket. See [Building real programs](apps.md) for a web server and a real-time Discord bot.

## 10. Tests

Functions named `test_...` run with `bolt test app.bt`, each in its own process:

```bolt
fn add(a: i64, b: i64) -> i64 { return a + b }

fn test_add() {
    assert(add(2, 2) == 4)
    assert(add(-1, 1) == 0, "adding opposites gives zero")
}

fn main() { println(add(1, 2)) }
```

## Next steps

- The [language guide](guide.md) covers everything in depth.
- The [standard library reference](reference.md) lists every function.
- [Building real programs](apps.md): web servers, APIs, Discord bots, C libraries.
- `bolt build app.bt -o app` makes a standalone native program.
