#!/usr/bin/env python3
"""Bolt's test suite, on any OS (Linux, macOS, Windows).

- every tests/*.bt is run normally and with --safe, and its output must equal tests/<name>.expected;
- every tests/errors/*.bt must be rejected by the compiler;
- `bolt test` must pass on examples/calc.bt and fail on tests/testmode/failing.bt;
- tests/net/*.bt exercise the operating-system and network built-ins.

usage: python3 tests/run.py
"""
import glob
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
BOLT = [sys.executable, os.path.join(HERE, "..", "bin", "bolt")]


def bolt(*args, cwd=HERE):
    r = subprocess.run([*BOLT, *args], cwd=cwd, capture_output=True, text=True)
    return r.returncode, (r.stdout + r.stderr).replace("\r\n", "\n")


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
                failed.append(f"{name} {' '.join(mode)}".strip())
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
    for f in failed:
        print("FAIL", f)
    print(f"{passed} passed, {len(failed)} failed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
