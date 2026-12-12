# Bolt Standard Library Reference

All of these are built in. You don't need to import anything. Each one can also be called with method syntax:
`len(xs)` and `xs.len()` mean the same thing.

Signature notation: `T` is any element type, `K`/`V` are map key/value types, and `num` is any numeric type.

- [Output](#output) · [Input & files](#input--files) · [Arrays](#arrays) · [Maps](#maps) · [Strings](#strings)
- [Conversions](#conversions) · [Math](#math) · [Random](#random) · [Time](#time) · [Parallelism](#parallelism) · [Program control](#program-control)
- [System](#system) · [Network (TCP)](#network-tcp) · [Library modules: json, http, strings](#library-modules)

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
| `free(a: [T])` | — | Release the array's memory now instead of at the next collection. |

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
| `free(m: {K: V})` | — | Release the map's memory now instead of at the next collection. |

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
| `time_unix()` | `i64` | Wall-clock time: seconds since 1970-01-01 UTC. |
| `sleep_ms(ms: i64)` | — | Pause the current thread for `ms` milliseconds. |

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

## Threads

`spawn f(args)` starts a function on a new thread and returns a `thread[T]` handle (`T` is `f`'s return type).
See the [guide, section 9](guide.md#9-threads-and-channels).

| Function | Returns | Description |
|---|---|---|
| `join(t: thread[T])` | `T` | Wait for the thread to finish and return its result. Can be called again. |
| `is_done(t)` | `bool` | Whether the thread has finished, without waiting. |
| `channel()` / `channel(n: i64)` | `chan[T]` | A new channel, unlimited or holding at most `n` values. `T` comes from the expected type: `let c: chan[str] = channel()`. |
| `send(c: chan[T], v: T)` | — | Queue a value; waits while a limited channel is full. Panics on a closed channel. |
| `recv(c)` | `T` | The next value, waiting for one. After `close`, once empty: the zero value (`0`, `""`, an empty array...). |
| `ready(c, ms: i64)` | `bool` | True when a value is waiting. Waits up to `ms` milliseconds (`-1`: as long as needed); false if none came or the channel is closed and empty. |
| `close(c)` | — | No more values will be sent; receivers finish what is queued. |
| `len(c)` | `i64` | Values queued right now. |
| `mutex()` | `mutex` | A new lock. |
| `lock(m)` / `unlock(m)` | — | Take the lock, waiting while another thread holds it / release it. |

`for v in c { ... }` receives from a channel until it is closed and empty.

```bolt
fn fetch(url: str, out: chan[str]) { send(out, http_get(url)) }

let pages: chan[str] = channel()
for u in urls { spawn fetch(u, pages) }          // all downloads at once
for i in 0..len(urls) { println(len(recv(pages))) }
```

## Memory

Memory is managed by a garbage collector (see the [guide](guide.md#21-garbage-collection-and-memory)).

| Function | Returns | Description |
|---|---|---|
| `gc()` | — | Run a collection now (it normally runs by itself). |
| `heap_size()` | `i64` | Bytes in use on the heap, garbage not yet collected included. |
| `free(x)` | — | Release an array or map right away. Optional: unreachable data is collected anyway. |

Environment variables: `BOLT_GC=off` disables collection, `BOLT_GC_LOG=1` reports each collection on stderr.

## Program control

| Function | Description |
|---|---|
| `assert(cond: bool)` / `assert(cond, msg: str)` | Panic if `cond` is false. Always checked, in every build mode. `bolt test` runs functions named `test_...` that use it ([guide](guide.md#20-testing-bolt-test)). |
| `panic(msg: str)` | Print `panic (line N): msg` to stderr and exit with status 101. |
| `exit(code: i64)` | Flush output and exit immediately. |

## System

These work the same on Linux, macOS and Windows.

| Function | Returns | Description |
|---|---|---|
| `os_name()` | `str` | `"linux"`, `"macos"`, `"windows"` (or `"unix"` for other systems). |
| `getenv(name: str)` | `str` | An environment variable's value, or `""` if it isn't set. |
| `file_exists(path: str)` | `bool` | Whether a file or folder exists. |
| `remove_file(path: str)` | `bool` | Delete a file. Returns whether it worked. |
| `shell(cmd: str)` | `i64` | Run a command with the system shell (`sh`, or `cmd.exe` on Windows) and return its exit code. Its output goes straight to the terminal. |
| `shell_output(cmd: str)` | `str` | Run a command and return what it printed to standard output. |

`shell` and `shell_output` hand `cmd` to the shell as it is, so never build a command from text a user typed
without quoting it. The `http` module avoids this by passing everything to `curl` through a file.

## Network (TCP, TLS, WebSockets)

Sockets are plain `i64` handles; `-1` means the call failed. Calls block until they can finish.

| Function | Returns | Description |
|---|---|---|
| `tcp_listen(port: i64)` | `i64` | A server socket listening on every interface. |
| `tcp_accept(server: i64)` | `i64` | Wait for the next client and return its connection. |
| `tcp_connect(host: str, port: i64)` | `i64` | Connect to a server by name or address (IPv4 or IPv6). |
| `tcp_send(sock: i64, data: str)` | `i64` | Send all of `data`. Returns the bytes sent, or `-1`. |
| `tcp_recv(sock: i64, max: i64)` | `str` | Receive up to `max` bytes: whatever has arrived, at least one byte. `""` when the other side has closed the connection. |
| `tcp_close(sock: i64)` | — | Close a socket. |
| `tcp_wait(sock: i64, timeout_ms: i64)` | `bool` | Wait until `sock` has data to read. False if `timeout_ms` passed first; a negative timeout waits forever. |
| `tls_connect(host: str, port: i64)` | `i64` | An encrypted (TLS) connection. The server's certificate is checked against `host` and the system's trusted certificates; `-1` if it can't be verified. Use the result with `tcp_send`, `tcp_recv`, `tcp_wait` and `tcp_close` like any socket. |
| `tls_available()` | `bool` | True if OpenSSL was found (see below). |

```bolt
let server = tcp_listen(9000)
loop {
    let conn = tcp_accept(server)
    let msg = tcp_recv(conn, 4096)
    tcp_send(conn, "you said: " + msg)
    tcp_close(conn)
}
```

TCP is a stream: one `tcp_send` can arrive as several `tcp_recv` results, and the other way round.

**TLS needs OpenSSL**, which Bolt loads when a program first uses it, so programs that don't use TLS don't need it
and building needs no OpenSSL headers. Linux has it already (`libssl3`). On macOS run `brew install openssl@3`. On
Windows, Git for Windows ships it, or install it with `winget install ShiningLight.OpenSSL.Light`; Bolt also
trusts the certificates in the Windows certificate store. Set `BOLT_LIBSSL` to the library's path if it is
somewhere unusual, and `SSL_CERT_FILE` to a CA bundle to trust other certificates.

### WebSockets

A WebSocket carries whole text messages both ways over one connection, so a server can push events the moment
they happen (this is how Discord's gateway works). The handle is a socket like any other.

| Function | Returns | Description |
|---|---|---|
| `ws_connect(url: str)` | `i64` | Open a `ws://` or `wss://` (TLS) WebSocket. `-1` on failure. |
| `ws_accept(conn: i64, request: str)` | `i64` | Server side: answer the upgrade request read with `http_read_request` and return the WebSocket, or `-1` if it wasn't one. |
| `ws_send(ws: i64, text: str)` | `bool` | Send one message. |
| `ws_recv(ws: i64, timeout_ms: i64)` | `str` | The next message. `""` if `timeout_ms` passed first or the connection closed (check `ws_is_open`). A negative timeout waits forever. Pings are answered for you, and fragmented messages are put back together. |
| `ws_is_open(ws: i64)` | `bool` | False once either side has closed the connection. |
| `ws_close(ws: i64)` | — | Send a close frame and close the connection. |
| `ws_close_code(ws: i64)` | `i64` | The code in the close frame the other side sent (for example Discord's 4004, "bad token"), 0 if none. |

```bolt
let ws = ws_connect("wss://echo.example.com/")
ws_send(ws, "hello")
loop {
    let msg = ws_recv(ws, 1000)                  // wait up to a second
    if !ws_is_open(ws) { break }
    if msg != "" { println("got: ", msg) } else { println("tick") }
}
```

A WebSocket server is a `tcp_accept` loop that calls `http_read_request` and `ws_accept`
([example](../tests/net/ws_echo_server.bt)). To serve several clients at once, handle each connection on its
own thread with `spawn`.

## Library modules

Modules written in Bolt, in the `lib/` folder. Load one with `import "name"`.

### json

Build JSON text and read values out of it.

| Function | Returns | Description |
|---|---|---|
| `json_quote(s: str)` | `str` | `s` as a JSON string, quotes and escapes included. |
| `json_obj()`, `json_add_str(o, key, v)`, `json_add_i64`, `json_add_f64`, `json_add_bool`, `json_add_raw(o, key, json)`, `json_end(o)` | `str` | Build an object one field at a time: `json_end(json_add_i64(json_obj(), "n", 1))` gives `{"n":1}`. |
| `json_array(items: [str])` | `str` | An array from already-encoded values. |
| `json_get(t: str, key: str)` | `str` | The raw JSON of a key's value in the object `t` (top level only), or `""` if it is missing. Call it again on the result to go deeper. |
| `json_items(t: str)` | `[str]` | The elements of an array, each as raw JSON. |
| `json_str(raw)` / `json_i64(raw)` / `json_f64(raw)` / `json_bool(raw)` | | Decode a raw value. `json_str` decodes escapes, including `\uXXXX`; `json_i64` also accepts numbers sent as strings (Discord ids, for example). |
| `json_is_null(raw)` | `bool` | True for `null` or a missing value. |

```bolt
import "json"
let user = "{\"name\": \"ann\", \"langs\": [\"bolt\", \"c\"], \"address\": {\"city\": \"Oslo\"}}"
println(json_str(json_get(user, "name")))                       // ann
println(len(json_items(json_get(user, "langs"))))               // 2
println(json_str(json_get(json_get(user, "address"), "city")))  // Oslo
```

### http

An HTTP client (https included) and helpers for writing servers. The client is written in Bolt on top of
`tcp_connect` and `tls_connect`: it follows redirects and decodes chunked replies. If OpenSSL can't be found it
falls back to the `curl` program (which ships with Linux, macOS and Windows 10 or newer), passing every argument
through a curl config file, never through the shell.

| Function | Returns | Description |
|---|---|---|
| `http_get(url)` | `str` | The body of a GET request (`""` on failure). |
| `http_request(method, url, headers: [str], body)` | `HttpResponse` | Any request. `headers` are lines like `"Authorization: Bearer xyz"`. The result has `status` (0 if no connection could be made) and `body`. |
| `http_post_json(url, json, headers: [str])` | `HttpResponse` | POST with `Content-Type: application/json`. |
| `http_read_request(conn)` | `str` | Server side: read a whole request (headers and body) from a connection. |
| `http_method(req)`, `http_path(req)`, `http_query(req)`, `http_query_param(req, name)`, `http_header(req, name)`, `http_body(req)` | `str` | Pick a request apart. |
| `http_respond(conn, status, content_type, body)` | — | Send a complete response. |

See [Building real programs](apps.md) for a web server and a Discord bot built with these.

### strings

`pad_left(s, width)`, `pad_right(s, width)`, `replace(s, from, to)`, `count(s, sub)`, `is_digits(s)` and more:
see [`lib/strings.bt`](../lib/strings.bt).

