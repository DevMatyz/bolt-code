# The `bolt` command

- [Installing](#installing) · [Commands](#commands) · [Flags](#flags) · [Environment variables](#environment-variables)
- [How it works](#how-it-works) · [Running tests](#running-tests) · [Choosing the C backend](#choosing-the-c-backend) · [Exit codes](#exit-codes)

## Installing

Bolt needs **Python 3.8+** and a C compiler: clang, gcc, or zig (`python3 -m pip install ziglang`, which works
on every platform and needs no admin rights).

**Linux and macOS**

```sh
git clone https://github.com/DevMatyz/bolt-code.git
cd bolt-code
./install.sh            # links `bolt` into ~/.local/bin
```

**Windows** (PowerShell)

```powershell
git clone https://github.com/DevMatyz/bolt-code.git
cd bolt-code
powershell -ExecutionPolicy Bypass -File install.ps1   # adds bin\ to your PATH; installs zig if you have no C compiler
bolt run examples\hello.bt                             # in a new terminal
```

On Windows, `bolt` is `bin\bolt.cmd`. It runs with zig, MinGW gcc, or clang (clang's default MSVC target needs
Visual Studio's build tools installed). `bolt build app.bt` makes `app.exe`, and the build cache lives in
`%LOCALAPPDATA%\bolt\cache`. Everything in the language works the same as on Linux and macOS, including
`par for`, `bolt test` and the network functions.

## Commands

```
bolt run    <file.bt> [flags] [-- program args...]   compile (cached) and run
bolt build  <file.bt> [-o out] [flags]               produce a standalone native executable
bolt test   <file.bt> [name-filter]                  run the file's test_ functions (see below)
bolt check  <file.bt>                                type-check only, no C compiler needed
bolt emit-c <file.bt> [--safe]                       print the generated C code
bolt version
```

## Flags

| Flag | Effect |
|---|---|
| `--safe` | Bounds-check every array/string index and check integer division by zero. Recommended while developing. |
| `--fast-math` | Let the C backend reorder float math (vectorizes reductions such as sums). Results may differ in the last bits. |
| `--portable` | Don't tune for the build machine's CPU. By default Bolt uses `-march=native`, so a binary built on a new CPU may not run on an older one. |
| `-o <path>` | Output path for `bolt build` (default: the source file name without `.bt`). |
| `-l<lib>` | Link a C library for `extern fn`, for example `-lsqlite3`. |
| `--cc <compiler>` | C backend to use, for example `--cc gcc`, `--cc clang-18` or `--cc "zig cc"`. See [Choosing the C backend](#choosing-the-c-backend). |

## Environment variables

| Variable | Effect |
|---|---|
| `BOLT_THREADS` | Threads used by `par for` and parallel `sort()` at run time (default: all cores). `BOLT_THREADS=1` makes everything sequential. |
| `BOLT_CC` | Default C backend compiler (may include arguments, e.g. `BOLT_CC="zig cc"`). |
| `BOLT_GC` | `BOLT_GC=off` turns the garbage collector off for a run: memory is then only freed at exit. |
| `BOLT_GC_LOG` | `BOLT_GC_LOG=1` prints one line per collection to stderr: live and freed memory, pause time. |
| `BOLT_GC_MIN` | Bytes allocated before the first collection (default 32 MB). Later collections wait for at least as much as is live. |
| `BOLT_GC_STRESS` | `BOLT_GC_STRESS=1` keeps the threshold at `BOLT_GC_MIN`, so collections happen far more often. For testing. |

## Examples

```sh
bolt run examples/hello.bt
bolt run --safe app.bt -- input.txt --verbose    # everything after -- goes to the program
bolt build app.bt -o app && ./app                # build a binary you can ship
bolt build app.bt --portable -o app-generic      # a binary that runs on any x86-64 CPU
bolt emit-c app.bt | less                        # see exactly what Bolt generates
```

## How it works

```
app.bt ──► lexer ──► parser ──► type checker + code generator ──► app.c ──► clang/gcc -O3 ──► app
```

- The compiler (`compiler/boltc.py`) type-checks the whole program and translates it to C (GNU C11).
- The C backend (the newest clang found, see below) compiles it with
  `-O3 -march=native -fwrapv -fno-math-errno -ffp-contract=off`, linking `-lm -pthread` (Linux, macOS) or
  `-lws2_32` (Windows).
  `-fwrapv` defines integer overflow as wrapping. `-ffp-contract=off` keeps float results bit-for-bit identical to
  IEEE 754 (and to Rust).
- The whole program becomes one C translation unit, so every function is visible to the optimizer
  (similar to link-time optimization).
- Builds are cached in `~/.cache/bolt` (`%LOCALAPPDATA%\bolt\cache` on Windows), keyed by the generated code and flags, so `bolt run` on an unchanged
  file starts instantly. Delete that folder to clear the cache.

## Running tests

`bolt test file.bt` compiles the file in `--safe` mode and runs every function whose name starts with `test_`
(they take no parameters and return nothing). Each test runs in its own process (on Windows, the test program
starts itself again for each test), so one panicking test doesn't stop
the others. A passing test's output is hidden, and a failing test's output is shown under it:

```
$ bolt test examples/calc.bt
running 5 tests
test test_precedence ... ok (0.3 ms)
test test_parentheses ... ok (0.2 ms)
...
5 passed, 0 failed
```

`bolt test file.bt power` runs only tests whose names contain `power`. The exit code is 0 if all tests passed and
1 otherwise. `main` is ignored, so tests can live next to the program they test.

## Choosing the C backend

Without `--cc` or `$BOLT_CC`, Bolt uses the **newest clang it can find**. It ranks by LLVM version every
`clang` and `clang-NN` on your `PATH`, plus the clang bundled in the
[`ziglang`](https://pypi.org/project/ziglang/) Python package if that is installed. gcc and `cc` come after
any clang. If the chosen compiler fails to build a program, Bolt tries the next one. `bolt version` shows which
backend is in use:

```
$ bolt version
bolt 1.6.0
C backend: /usr/local/lib/python3.13/site-packages/ziglang/zig cc (clang 22)
```

Newer LLVM versions produce better code for some loops. If your system clang is old, one command gets you a
current one without touching the system compiler:

```sh
python3 -m pip install ziglang      # 100 MB download (400 MB installed), includes clang 22; Bolt picks it up automatically
```

On the benchmark machine this made nbody about 2% faster than the system's clang 18. The other benchmarks were
unchanged, within noise (see [Performance](performance.md)).

## Exit codes

| Code | Meaning |
|---|---|
| 0 | success (or the value returned from `fn main() -> i32`) |
| 1 | compile error |
| 2 | usage error, or the C backend failed |
| 101 | the program panicked |
| 102 | out of memory |
