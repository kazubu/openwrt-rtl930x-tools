#!/bin/bash
# run-all.sh : set the test bed up, run every test, take it down again
# run-all.sh --tester : every test that runs with a PacketWyrm tester instead
cd "$(dirname "$0")"
fail=0
run() { echo "== $*"; "$@" || fail=1; }
if [ "$1" = --tester ]; then
	run ./rate.py
	run ./sizes.py
	run ./l2.py
	run ./acl.py --tester
	run ./exclusive.py
	run ./aclfill.py
	run ./hosttable.py --tester --v6 1200 --v4 200 --min-host 1200
	run ./hosttable.py --tester --dense 96 --v6 280 --min-host 280
	run ./churn.py
	run ./exceptions.py
	run ./flap.py
	run ./moves.py
	run ./alone.py
	run ./vlans.py
else
	./netns.sh up || exit 1
	run ./forward.sh
	run ./acl.py
	run ./exclusive.py
	run ./hosttable.py --v6 1200 --v4 200 --min-host 1200
	run ./hosttable.py --dense 96 --v6 280 --min-host 280
	./netns.sh down
fi
[ $fail = 0 ] && echo "all tests passed" || echo "SOME TESTS FAILED"
exit $fail
