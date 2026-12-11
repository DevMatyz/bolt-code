#!/usr/bin/env bash
# Runs every tests/*.bt and compares stdout with tests/*.expected,
# and checks that tests/errors/*.bt are rejected by the compiler.
cd "$(dirname "$0")"
BOLT=../bin/bolt
pass=0; fail=0
for f in *.bt; do
  exp="${f%.bt}.expected"
  for mode in "" "--safe"; do
    if [ "$($BOLT run "$f" $mode 2>&1)" = "$(cat "$exp")" ]; then pass=$((pass+1)); else fail=$((fail+1)); echo "FAIL $f $mode"; fi
  done
done
for f in errors/*.bt; do
  if $BOLT check "$f" >/dev/null 2>&1; then fail=$((fail+1)); echo "FAIL (should not compile) $f"; else pass=$((pass+1)); fi
done
# bolt test: a passing test file must exit 0, a failing one must not
if $BOLT test ../examples/calc.bt >/dev/null 2>&1; then pass=$((pass+1)); else fail=$((fail+1)); echo "FAIL bolt test examples/calc.bt"; fi
if $BOLT test testmode/failing.bt >/dev/null 2>&1; then fail=$((fail+1)); echo "FAIL bolt test should fail: testmode/failing.bt"; else pass=$((pass+1)); fi
echo "$pass passed, $fail failed"
[ $fail -eq 0 ]
