#!/usr/bin/env python3
"""Bolt's test suite, on any OS (Linux, macOS, Windows).

- every tests/*.bt is run normally, with --safe, and with the garbage collector running very often, and its
  output must equal tests/<name>.expected;
- every tests/errors/*.bt must be rejected by the compiler;
- `bolt test` must pass on examples/calc.bt and fail on tests/testmode/failing.bt;
- tests/net/*.bt exercise the operating-system and network built-ins.

usage: python3 tests/run.py
"""
import glob
import os
import socket
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
BOLT = [sys.executable, os.path.join(HERE, "..", "bin", "bolt")]


def bolt(*args, cwd=HERE):
    r = subprocess.run([*BOLT, *args], cwd=cwd, capture_output=True, text=True)
    return r.returncode, (r.stdout + r.stderr).replace("\r\n", "\n")


def wait_for_port(port, proc, seconds=60):
    end = time.time() + seconds
    while time.time() < end and proc.poll() is None:
        try:
            socket.create_connection(("127.0.0.1", port), timeout=1).close()
            return True
        except OSError:
            time.sleep(0.1)
    return False


def websocket_tests():
    """A Bolt WebSocket server, talked to by a Bolt client and by a Python client sending hand-made frames."""
    net = os.path.join(HERE, "net")
    port = 47000 + os.getpid() % 2000
    exe = os.path.join(tempfile.gettempdir(), f"bolt_ws_server_{os.getpid()}" + (".exe" if os.name == "nt" else ""))
    rc, out = bolt("build", os.path.join(net, "ws_echo_server.bt"), "-o", exe)
    if rc != 0:
        return [f"websocket server did not build: {out[-500:]}"]
    proc = subprocess.Popen([exe, str(port)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    failed = []
    try:
        if not wait_for_port(port, proc):
            return ["websocket server did not start"]
        # wait_for_port's probe connection counts as nothing: the server skips connections without a handshake
        rc, out = bolt("run", os.path.join(net, "ws_client.bt"), "--", str(port))
        with open(os.path.join(net, "ws_client.expected")) as f:
            if out.strip() != f.read().strip():
                failed.append("net/ws_client.bt:\n" + out)
        r = subprocess.run([sys.executable, os.path.join(net, "ws_raw_client.py"), str(port)],
                           capture_output=True, text=True, timeout=120)
        with open(os.path.join(net, "ws_raw_client.expected")) as f:
            if r.stdout.replace("\r\n", "\n").strip() != f.read().strip():
                failed.append("net/ws_raw_client.py:\n" + r.stdout + r.stderr)
        proc.wait(timeout=30)
    finally:
        if proc.poll() is None:
            proc.kill()
        try:
            os.remove(exe)
        except OSError:
            pass
    return failed


def show(got, want):
    """The first lines where the output differs from what was expected, for the FAIL report."""
    g, w = got.replace("\r\n", "\n").split("\n"), want.split("\n")
    i = next((k for k in range(max(len(g), len(w))) if k >= len(g) or k >= len(w) or g[k] != w[k]), 0)
    return (f"\n    line {i + 1}: expected {w[i] if i < len(w) else '(end)'!r}"
            f"\n    got: {g[i:i + 4]!r} ({len(g)} lines)")


def main():
    passed, failed = 0, []
    for src in sorted(glob.glob(os.path.join(HERE, "*.bt"))):
        name = os.path.basename(src)
        with open(src[:-3] + ".expected") as f:
            want = f.read().replace("\r\n", "\n")
        for mode in ([], ["--safe"]):
            _, out = bolt("run", name, *mode)
            if out.rstrip("\n") == want.rstrip("\n"):
                passed += 1
            else:
                failed.append(f"{name} {' '.join(mode)}".strip() + show(out, want))
    # again with the garbage collector running every 20 KB of allocation, to catch anything it frees too early
    stress = {**os.environ, "BOLT_GC_STRESS": "1", "BOLT_GC_MIN": "20000"}
    for src in sorted(glob.glob(os.path.join(HERE, "*.bt"))):
        name = os.path.basename(src)
        with open(src[:-3] + ".expected") as f:
            want = f.read().replace("\r\n", "\n")
        r = subprocess.run([*BOLT, "run", name], cwd=HERE, capture_output=True, text=True, env=stress)
        if (r.stdout + r.stderr).replace("\r\n", "\n").rstrip("\n") == want.rstrip("\n"):
            passed += 1
        else:
            failed.append(f"{name} (collector stress test)" + show(r.stdout + r.stderr, want))
    for src in sorted(glob.glob(os.path.join(HERE, "errors", "*.bt"))):
        rc, _ = bolt("check", src)
        if rc != 0:
            passed += 1
        else:
            failed.append(f"should not compile: errors/{os.path.basename(src)}")
    rc, _ = bolt("test", os.path.join(HERE, "..", "examples", "calc.bt"))
    passed, failed = (passed + 1, failed) if rc == 0 else (passed, failed + ["bolt test examples/calc.bt"])
    rc, out = bolt("test", os.path.join(HERE, "testmode", "failing.bt"))
    if rc != 0 and "test_fails ... FAILED" in out and "test_ok ... ok" in out:
        passed += 1
    else:
        failed.append("bolt test should report one failure: testmode/failing.bt")
    ws_failed = websocket_tests()
    passed += 2 - min(2, len(ws_failed))
    failed += ws_failed
    for f in failed:
        print("FAIL", f)
    print(f"{passed} passed, {len(failed)} failed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
