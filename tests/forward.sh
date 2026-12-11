#!/bin/bash
# forward.sh : traffic between the two VLANs must be routed by the ASIC
#
# Sends pings both ways and, with IPERF3 set, a TCP stream. The firewall rule
# netns.sh put on the switch counts what its CPU forwarded: after the first
# packets, which resolve the neighbours, that must stay still.
. "$(dirname "$0")/lib.sh"

cpu_fwd() {
	sw 'nft list chain inet fw4 forward' | grep asic-test | grep -o 'packets [0-9]*' | cut -d' ' -f2
}

fail=0
check() {	# check <what> <command...>
	local what=$1 before after out; shift
	before=$(cpu_fwd)
	out=$("$@" 2>&1); rc=$?
	after=$(cpu_fwd)
	if [ $rc -ne 0 ] || [ "$before" != "$after" ]; then
		echo "$what: FAIL (rc $rc, $((after - before)) packets forwarded by the CPU)"; echo "$out" | tail -3; fail=1
	else
		echo "$what: ok${out:+ ($out)}"
	fi
}

flood() {	# flood <ns> <ping args...> : all of 2000 back
	local n=$1; shift
	ns $n ping -f -c 2000 -q "$@" | grep -q ' 2000 received'
}

[ -n "$(cpu_fwd)" ] || { echo "run netns.sh up first" >&2; exit 2; }
ns v100 ping -c 2 -q 192.168.200.2 >/dev/null; ns v100 ping -6 -c 2 -q fd88:200::2 >/dev/null
ns v200 ping -c 2 -q 192.168.100.2 >/dev/null; ns v200 ping -6 -c 2 -q fd88:100::2 >/dev/null

check "IPv4 100->200" flood v100 192.168.200.2
check "IPv4 200->100" flood v200 192.168.100.2
check "IPv6 100->200" flood v100 -6 fd88:200::2
check "IPv6 200->100" flood v200 -6 fd88:100::2

if [ -n "$IPERF3" ]; then
	rate() { ns v100 $IPERF3 "$@" -t 5 -P 4 | awk '/SUM.*receiver/ { print $6, $7 }'; }
	ns v200 $IPERF3 -s -D >/dev/null 2>&1; sleep 1
	check "IPv4 TCP" rate -c 192.168.200.2
	check "IPv6 TCP" rate -6 -c fd88:200::2
	for p in $(sudo -n ip netns pids v200); do sudo -n kill $p; done
fi

n=$(sw 'grep -c " fwd " /sys/kernel/debug/realtek_otto_l3/routes')
echo "$n routes forwarded by the ASIC"
exit $fail
