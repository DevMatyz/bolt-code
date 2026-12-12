# Building real programs

Bolt is good for more than benchmarks. With its built-in networking, the `json` and `http` modules, and
`extern fn` for any C library, you can write web servers, API clients, bots and command-line tools. All of them
work on Linux, macOS and Windows.

- [A web server](#a-web-server)
- [Calling web APIs](#calling-web-apis)
- [Discord: webhooks and bots](#discord-webhooks-and-bots)
- [Command-line tools](#command-line-tools)
- [Using C libraries](#using-c-libraries)
- [What Bolt can't do yet](#what-bolt-cant-do-yet)

## A web server

[`examples/http_server.bt`](../examples/http_server.bt) serves an HTML page and a JSON API in about 70 lines.
Each connection is handled on its own thread, so a slow client doesn't hold up the others:

```bolt
import "http"
import "json"

fn handle(conn: i64) {
    let req = http_read_request(conn)
    if http_path(req) == "/api/hello" {
        var o = json_obj()
        o = json_add_str(o, "message", "hello, " + http_query_param(req, "name"))
        http_respond(conn, 200, "application/json", json_end(o))
    } else {
        http_respond(conn, 200, "text/html", "<h1>Hello from Bolt</h1>")
    }
    tcp_close(conn)
}

fn main() {
    let server = tcp_listen(8080)
    loop {
        let conn = tcp_accept(server)
        spawn handle(conn)            // one thread per request
    }
}
```

```sh
bolt run examples/http_server.bt        # then open http://localhost:8080
```

Data that every request touches, like the example's visit counter, is shared between threads: guard it with a
`mutex` ([threads](guide.md#9-threads-and-channels)). The garbage collector keeps memory flat however long the
server runs. It speaks plain HTTP; put it behind a reverse proxy such as Caddy or nginx if it must serve https
on the internet. A thread per connection is fine for hundreds of clients at once; Bolt has no async I/O for
tens of thousands.

## Calling web APIs

`http_request` makes any HTTP or HTTPS request and `json_get` reads the answer:

```bolt
import "http"
import "json"

fn main() {
    let r = http_request("GET", "https://api.github.com/repos/DevMatyz/bolt-code",
                         ["User-Agent: bolt", "Accept: application/vnd.github+json"], "")
    if r.status != 200 { panic("GitHub answered " + to_str(r.status)) }
    println("stars: ", json_i64(json_get(r.body, "stargazers_count")))
    println("language: ", json_str(json_get(r.body, "language")))
}
```

Keep tokens out of your source code: read them with `getenv("MY_TOKEN")`.

## Discord: webhooks and bots

**Post to a channel with a webhook.** [`examples/discord_webhook.bt`](../examples/discord_webhook.bt) sends a
message with an embed. Create a webhook in Server Settings > Integrations > Webhooks, then:

```sh
export DISCORD_WEBHOOK_URL="https://discord.com/api/webhooks/..."   # Windows: set DISCORD_WEBHOOK_URL=...
bolt run examples/discord_webhook.bt -- "Build finished ✅"
```

**A bot that answers commands.** [`examples/discord_bot.bt`](../examples/discord_bot.bt) answers `!ping`,
`!roll`, `!fib` and `!help`. The setup steps are at the top of the file: create an application, copy its bot
token, turn on the Message Content Intent, invite the bot, and set `DISCORD_TOKEN`:

```sh
export DISCORD_TOKEN="..."          # Windows: set DISCORD_TOKEN=...
bolt run examples/discord_bot.bt
```

It connects to Discord's real-time gateway over a WebSocket, so messages arrive the moment they're sent, with no
polling. The whole protocol is about 60 lines of the example: receive `hello`, send `identify` with the token,
send a heartbeat every few seconds (`ws_recv` with a timeout makes that a plain loop), and handle the
`MESSAGE_CREATE` events. Replies go out through Discord's REST API with `http_post_json`. Adding a command is one
more `if` in its `answer` function. It reconnects when Discord asks it to, and stops with a clear message if the
token is wrong (close code 4004) or the Message Content Intent is off (4014). Set `DISCORD_CHANNEL` to answer in
one channel only.

**Could you port the Discord app itself to Bolt?** No. The Discord client is a large closed-source Electron
application (JavaScript, a web UI, voice and video codecs). Bolt has no graphical user interface toolkit and no
audio, so it can't replace it. What Bolt is good at here is the server side: bots, webhooks, integrations and
services that talk to Discord's API and gateway.

## Command-line tools

`args()`, `read_line()`, `read_file`, `write_file`, `shell_output` and f-strings cover most tools:

```bolt
fn main() {
    let a = args()
    if len(a) < 2 { eprintln("usage: lines <file>"); exit(2) }
    var n = 0
    for line in split(read_file(a[1]), "\n") {
        if len(trim(line)) > 0 { n += 1 }
    }
    println(f"{n} non-empty lines")
}
```

`bolt build tool.bt -o tool` gives a standalone native program (`tool.exe` on Windows) that you can copy to any
machine with the same operating system. It doesn't need Bolt, Python or a C compiler to run.

## Using C libraries

Any C library is one `extern fn` away (see the [guide](guide.md#18-calling-c-extern-fn)). For example, SQLite's
version function:

```bolt
extern fn sqlite3_libversion_number() -> i32

fn main() { println("SQLite ", sqlite3_libversion_number()) }
```

```sh
bolt run -lsqlite3 app.bt
```

`extern fn` passes and returns numbers and `bool`. Functions that take strings, pointers, callbacks or C
structs need a small C wrapper with a numeric interface.

## What Bolt can't do yet

Be realistic about these before starting a big project:

- **No GUI toolkit.** Desktop apps with windows and buttons need a C library through `extern fn` and
  wrappers. A web page served by Bolt is often the easier interface.
- **No async I/O.** Concurrency comes from threads (`spawn`, channels, mutexes): fine for hundreds of
  connections, but each thread has its own stack, so not for tens of thousands at once.
- **TLS needs OpenSSL on the machine** (see [Network](reference.md#network-tcp-tls-websockets)). Without it,
  `http` falls back to curl and `wss://` doesn't work.
- **No generics or closures**, so containers of your own types are written per type.
- **No package manager.** Share code by copying `.bt` files or putting them in `lib/`.
