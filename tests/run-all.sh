#!/bin/bash
# run-all.sh : set the test bed up, run every test, take it down again
cd "$(dirname "$0")"
./netns.sh up || exit 1
fail=0
run() { echo "== $*"; "$@" || fail=1; }
run ./forward.sh
run ./acl.py
run ./hosttable.py --v6 1200 --v4 200 --min-host 1200
run ./hosttable.py --dense 96 --v6 280 --min-host 280
./netns.sh down
[ $fail = 0 ] && echo "all tests passed" || echo "SOME TESTS FAILED"
exit $fail
