#!/bin/bash
# repotests.sh [--full] <test files> [pytest options]: the unit tests named, never the whole suite by mistake.
#
#   bash tools/repotests.sh tests/test_places.py tests/test_costs.py
#   bash tools/repotests.sh -n 4 --dist loadfile tests/test_ocr*.py        four files at a time
#   bash tools/repotests.sh --full -n 4 --dist loadfile tests              the whole suite
#
# - Without a test file it stops: pytest without one runs the whole suite, which a list that came out empty would start.
# - More than 70 test files need --full.
# - It says first how many tests in how many files will run.
# - With -n, the tests marked "serial" (their result depends on the time) run after the others, one at a time.
# - The other options go to pytest. Write one that takes a value as --option=value: only the common ones are known below.
# - Its exit code is pytest's own (with -n, the first run's that failed), or 64 when it refused to start.
# Paths are relative to pipeline/, wherever it is started from. Python: pipeline/.venv if there is one, else python3.
MOST=70
refuse() { echo "repotests.sh: $1" >&2; exit 64; }
cd "$(dirname "${BASH_SOURCE[0]}")/.." || exit 64

full= workers= dist= marks= report= named= skip=
args=() look=()                                        # look: the same without -q and -v, which change how the tests are listed
for a in "$@"; do
  if [ "$a" = --full ]; then full=1; continue; fi
  args+=("$a")
  if [ -n "$skip" ]; then skip=; look+=("$a"); continue; fi     # an option's value is never a test file
  case "$a" in
    -n|--numprocesses) workers=1 skip=1 ;;
    -n*|--numprocesses=*) workers=1 ;;
    --dist) dist=1 skip=1 ;;
    --dist=*) dist=1 ;;
    -m) marks=1 skip=1 ;;
    -m*) marks=1 ;;
    --junitxml|--junit-xml) report=1 skip=1 ;;
    --junitxml=*|--junit-xml=*) report=1 ;;
    -k|-p|-c|-o|-r|-W|--deselect|--ignore|--maxfail|--tb|--durations|--basetemp|--rootdir|--confcutdir|--log-file|--log-level) skip=1 ;;
    -q*|--quiet|-v*|--verbose) continue ;;
    -*) ;;
    *) [ -e "${a%%::*}" ] || refuse "no such test file: $a (the value of an option? Write --option=value)"
       named=1 ;;
  esac
  look+=("$a")
done
[ -n "$named" ] || refuse 'name the test files (the whole suite: --full tests)'
[ -z "$workers" ] || [ -z "$marks" ] || refuse '-m cannot be used with -n, which picks the tests marked "serial" itself'
[ -z "$workers" ] || [ -z "$report" ] || refuse '--junitxml cannot be used with -n, which runs pytest twice: the second report would replace the first'

py=python3
if [ -x .venv/bin/python ]; then py=.venv/bin/python; PATH="$PWD/.venv/bin:$PATH"; export PATH; fi

list=$("$py" -m pytest --collect-only -q "${look[@]}" -n 0 2>&1); code=$?
[ $code = 0 ] || { printf '%s\n' "$list"; exit $code; }
ids=$(printf '%s\n' "$list" | grep '\.py::')                          # a path may hold spaces
tests=$(printf '%s\n' "$ids" | wc -l | tr -d ' '); files=$(printf '%s\n' "$ids" | sed 's/\.py::.*//' | sort -u | wc -l | tr -d ' ')
echo "$tests tests in $files files"
[ "$files" -le $MOST ] || [ -n "$full" ] || refuse "$files test files are more than $MOST: add --full if you mean it"

if [ -z "$workers" ]; then "$py" -m pytest "${args[@]}"; exit $?; fi

[ -n "$dist" ] || args+=(--dist loadfile)
"$py" -m pytest "${args[@]}" --no-loadscope-reorder -m 'not serial'; first=$?      # in the order given
case $first in 0|1|5) ;; *) exit $first ;; esac                                   # stopped, or not started: 5 is "no test"
echo 'the tests marked "serial", one at a time:'
"$py" -m pytest "${args[@]}" -n 0 -m serial; second=$?
if [ $first = 1 ]; then exit 1; fi
if [ $second = 5 ]; then exit $first; fi
exit $second
