#!/usr/bin/env python3
"""rate.py : the ASIC must route between the two VLANs at the rate of the ports

A PacketWyrm tester sends IPv4 and IPv6 both ways between VLAN 100 and VLAN
200 and counts every frame: none may be lost or come twice, and the CPU may
forward none of them. The hosts are static neighbours, set before the switch
has seen their MACs, so this also checks that the routes turn to forwarding
once it has."""
import argparse, sys, time
import tester
from tester import Host

ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
ap.add_argument('--rate', type=float, default=9.5, help='Gbit/s per port, both directions at once (default 9.5)')
ap.add_argument('--seconds', type=int, default=30)
ap.add_argument('--frame-len', type=int, default=512)
ap.add_argument('--flows', type=int, default=4, help='flows, up to %d: more than 4 repeat the 4 with other UDP ports' % tester.MAX_FLOWS)
args = ap.parse_args()

tester.need_tester()
a4, b4 = Host(0, 100, '192.168.100.10', 10), Host(1, 200, '192.168.200.10', 10)
a6, b6 = Host(0, 100, 'fd88:100::10', 10), Host(1, 200, 'fd88:200::10', 10)
hosts = [a4, b4, a6, b6]
pairs = ([(a4, b4), (b4, a4), (a6, b6), (b6, a6)] * (args.flows // 4 + 1))[:args.flows]

fail = 0
tester.neighbours(hosts, 'del')
tester.firewall(True)
try:
    tester.neighbours(hosts)
    stats = tester.run(pairs, seconds=args.seconds, port_rate=args.rate * 1e9, frame_len=args.frame_len)
    before = tester.cpu_forwarded()
    stats = tester.run(pairs, seconds=args.seconds, port_rate=args.rate * 1e9, frame_len=args.frame_len, settle=0)
    cpu = tester.cpu_forwarded() - before
    if tester.report('%g Gbit/s per port, %d s' % (args.rate, args.seconds), pairs, stats):
        fail = 1
    if cpu:
        print('FAIL: the CPU forwarded %d packets' % cpu)
        fail = 1
finally:
    tester.pw('test', 'stop')
    tester.neighbours(hosts, 'del')
    tester.firewall(False)
sys.exit(fail)
