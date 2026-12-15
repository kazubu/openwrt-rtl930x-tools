#!/usr/bin/env python3
"""flap.py : after a link went down and came back the ASIC must route as before

A PacketWyrm tester sends IPv4 and IPv6 both ways between VLAN 100 and VLAN
200 at the rate of the ports while a port of the switch is set down and up
again. The switch drops what it learned on a port that goes down, and the
routes through it have to find their next hop again. Once the link is back,
no frame may be lost or come twice, and the CPU may forward none: neither
right after, nor when the link was down for longer than the 15 seconds
between two checks of the neighbours."""
import argparse, sys, time
import tester
from tester import Host
from testbed import sw

ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
ap.add_argument('--rate', type=float, default=9.5, help='Gbit/s per port, both directions at once (default 9.5)')
ap.add_argument('--seconds', type=int, default=5, help='of counted frames after each link down (default 5)')
ap.add_argument('--wait', type=float, default=5, help='seconds after the link is back before frames are counted (default 5)')
ap.add_argument('--frame-len', type=int, default=512)
args = ap.parse_args()

tester.need_tester()
a4, b4 = Host(0, 100, '192.168.100.10', 10), Host(1, 200, '192.168.200.10', 10)
a6, b6 = Host(0, 100, 'fd88:100::10', 10), Host(1, 200, 'fd88:200::10', 10)
hosts = [a4, b4, a6, b6]
pairs = [(a4, b4), (b4, a4), (a6, b6), (b6, a6)]
rate = args.rate * 1e9

def counted(what):
    before = tester.cpu_forwarded()
    stats = tester.run(pairs, seconds=args.seconds, port_rate=rate, frame_len=args.frame_len, settle=0)
    cpu = tester.cpu_forwarded() - before
    bad = bool(tester.report(what, pairs, stats))
    if cpu:
        print('FAIL: the CPU forwarded %d packets' % cpu)
    if not tester.forwarding(hosts):
        print('FAIL: not every route forwards')
        bad = True
    return bad or bool(cpu)

fail = 0
tester.neighbours(hosts, 'del')
tester.firewall(True)
try:
    tester.neighbours(hosts)
    tester.run(pairs, seconds=1, port_rate=rate, frame_len=args.frame_len)
    fail |= counted('before')
    for port, down in ((1, 2), (0, 2), (1, 20), (0, 20)):
        dev = tester.PORTS[port]
        # the link goes down under the flows, as a cable that is pulled
        tester.load(pairs, rate, args.frame_len, None)
        tester.pw('test', 'start')
        time.sleep(2)
        sw('ip link set %s down; sleep %d; ip link set %s up' % (dev, down, dev))
        end = time.time() + 30
        while 'LOWER_UP' not in sw('ip link show dev %s' % dev):
            if time.time() > end:
                sys.exit('%s did not come back' % dev)
            time.sleep(1)
        time.sleep(args.wait)
        tester.pw('test', 'stop')
        fail |= counted('%s down for %d s, %g s after it came back' % (dev, down, args.wait))
finally:
    tester.pw('test', 'stop')
    tester.neighbours(hosts, 'del')
    tester.firewall(False)
sys.exit(fail)
