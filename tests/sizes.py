#!/usr/bin/env python3
"""sizes.py : the ASIC must route frames of every length at the rate of the ports

A PacketWyrm tester sends IPv4 and IPv6 both ways between VLAN 100 and VLAN
200, with frames of one length after the other and then of all lengths mixed:
none may be lost or come twice, and the CPU may forward none. The lengths are
those around the powers of two and both ends of what the tester sends, without
the FCS. A flow asked for a frame shorter than it can have sends its shortest:
78 bytes for IPv4 and 98 for IPv6.

Before them come the shortest frames there are, 64 bytes on the wire for IPv4
and 70 for IPv6. They have no room for the tester's header, so all that is
known of them is how many arrived.

  sizes.py [--rate GBIT] [--seconds N] [length ...]"""
import argparse, sys
import tester
from tester import Host

SHORTEST, LONGEST = 78, 1518

ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
ap.add_argument('--rate', type=float, default=9.5, help='Gbit/s per port, both directions at once (default 9.5)')
ap.add_argument('--seconds', type=int, default=5, help='for each length (default 5)')
ap.add_argument('lengths', type=int, nargs='*')
args = ap.parse_args()
lengths = args.lengths or [SHORTEST, 98, 99, 127, 128, 129, 255, 256, 257, 511, 512, 513,
                           1023, 1024, 1025, LONGEST - 1, LONGEST]

tester.need_tester()
a4, b4 = Host(0, 100, '192.168.100.10', 10), Host(1, 200, '192.168.200.10', 10)
a6, b6 = Host(0, 100, 'fd88:100::10', 10), Host(1, 200, 'fd88:200::10', 10)
hosts = [a4, b4, a6, b6]
pairs = [(a4, b4), (b4, a4), (a6, b6), (b6, a6)]

fail = 0
tester.neighbours(hosts, 'del')
tester.firewall(True)
try:
    tester.neighbours(hosts)
    tester.run(pairs, seconds=2, port_rate=1e8)
    cpu = tester.cpu_forwarded()
    if not args.lengths:
        stats = tester.run(pairs, seconds=args.seconds, port_rate=args.rate * 1e9, frame_len=60, settle=0, raw=True)
        if tester.report('64 bytes on the wire, 70 for IPv6, counted only', pairs, stats):
            fail = 1
    for what, length in [('%d bytes' % l, l) for l in lengths] + \
                        ([] if args.lengths else [('%d to %d bytes mixed' % (SHORTEST, LONGEST), (SHORTEST, LONGEST, 1))]):
        stats = tester.run(pairs, seconds=args.seconds, port_rate=args.rate * 1e9, frame_len=length, settle=0)
        if tester.report(what, pairs, stats):
            fail = 1
    cpu = tester.cpu_forwarded() - cpu
    if cpu:
        print('FAIL: the CPU forwarded %d packets' % cpu)
        fail = 1
finally:
    tester.pw('test', 'stop')
    tester.neighbours(hosts, 'del')
    tester.firewall(False)
sys.exit(fail)
