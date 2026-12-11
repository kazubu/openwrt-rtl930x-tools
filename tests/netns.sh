#!/bin/bash
# netns.sh up|down : the two ends of the test bed and what the switch needs for it
#
# up:   netns v100 (192.168.100.2, fd88:100::2 on VLAN 100 of SRC_IF) and v200
#       (192.168.200.2, fd88:200::2 on VLAN 200 of DST_IF), each with the switch
#       as its gateway; on the switch, firewall rules that let the two VLAN
#       devices talk, marked "asic-test"
# down: all of that away again
. "$(dirname "$0")/lib.sh"

FW='nft -a list table inet fw4 2>/dev/null | grep asic-test | while read -r l; do
	h=${l##*handle }
	nft delete rule inet fw4 forward handle $h 2>/dev/null || nft delete rule inet fw4 input handle $h
done'

down() {
	for n in v100 v200; do
		# a server left running in a namespace keeps it, and its VLAN device, alive
		for p in $(sudo -n ip netns pids $n 2>/dev/null); do sudo -n kill $p; done
		sudo -n ip netns del $n 2>/dev/null
	done
	sw "$FW"
	sleep 1
}

case "$1" in
up)
	down
	for s in "v100 $SRC_IF 100" "v200 $DST_IF 200"; do
		set -- $s
		sudo -n ip link set $2 up
		sudo -n ip netns add $1
		sudo -n ip link add link $2 name $2.$3 type vlan id $3 || exit 1
		sudo -n ip link set $2.$3 netns $1
		ns $1 sh -c "ip link set lo up; ip link set $2.$3 up
			ip addr add 192.168.$3.2/24 dev $2.$3; ip -6 addr add fd88:$3::2/64 dev $2.$3 nodad
			ip route add default via 192.168.$3.1; ip -6 route add default via fd88:$3::1"
	done
	sw "nft insert rule inet fw4 forward iifname \"$SW_BRIDGE.*\" oifname \"$SW_BRIDGE.*\" counter accept comment \\\"asic-test\\\"
	    nft insert rule inet fw4 input iifname \"$SW_BRIDGE.*\" counter accept comment \\\"asic-test\\\""
	sleep 2
	ns v100 ping -c 2 -q 192.168.200.2 >/dev/null && ns v100 ping -6 -c 2 -q fd88:200::2 >/dev/null ||
		{ echo "no traffic through the switch" >&2; exit 1; }
	echo "test bed up"
	;;
down)
	down
	;;
*)
	echo "usage: $0 up|down" >&2; exit 2
	;;
esac
