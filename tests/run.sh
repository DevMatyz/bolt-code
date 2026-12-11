#!/usr/bin/env sh
# Runs the test suite (see tests/run.py, which also works on Windows).
exec python3 "$(dirname "$0")/run.py" "$@"
