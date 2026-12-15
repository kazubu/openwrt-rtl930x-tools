#!/usr/bin/env python3
"""moves.py : a host that changes its MAC or its port must keep its traffic

A PacketWyrm tester sends IPv4 and IPv6 both ways between a host in VLAN 100
and one in VLAN 200 at the rate of the ports. Then the host in VLAN 200

- comes back with another MAC: its neighbour entry changes under the flows,
  and the routes must go through the L2 entry of the new MAC, the entry of
  the old one a next hop no longer;
- moves to the other port of the tester, which gets VLAN 200 for it: the
  switch learns the MAC there, and the routes must follow it.

After each, no frame may be lost or come twice, and the CPU may forward none.
The VLAN goes into /etc/config/network of the switch, which is put back."""
import argparse, sys, time
import tester
from tester import Host
from testbed import sw

BACKUP = '/etc/config/network.pre-movetest'
FDB = '/sys/kernel/debug/realtek_otto_fdb/fdb'

ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
ap.add_argument('--rate', type=float, default=9.5, help='Gbit/s per port, both directions at once (default 9.5)')
ap.add_argument('--seconds', type=int, default=5)
ap.add_argument('--wait', type=float, default=20, help='seconds the flows run on after a change, the driver checks its neighbours every 15 (default 20)')
ap.add_argument('--frame-len', type=int, default=512)
args = ap.parse_args()

tester.need_tester()
if sw('test -e %s && echo there' % BACKUP).strip():
    sys.exit('%s is on the switch: an earlier run did not finish. Move it back to /etc/config/network first' % BACKUP)
rate = args.rate * 1e9
a4, a6 = Host(0, 100, '192.168.100.10', 10), Host(0, 100, 'fd88:100::10', 10)

def there(port, n):
    """The host of VLAN 200 behind a port of the tester, with MAC n of the second port"""
    hosts = Host(port, 200, '192.168.200.10', n), Host(port, 200, 'fd88:200::10', n)
    for h in hosts:
        h.mac = tester.host_mac(1, n)
    return hosts

def pairs(b):
    return [(a4, b[0]), (b[0], a4), (a6, b[1]), (b[1], a6)]

def next_hop(mac):
    """Whether the L2 entry of a MAC is one a route goes through"""
    lines = sw('cat ' + FDB).splitlines()
    return any('mac ' + mac in l and 'next_hop' in lines[i + 1] for i, l in enumerate(lines[:-1]))

def counted(what, b):
    before = tester.cpu_forwarded()
    stats = tester.run(pairs(b), seconds=args.seconds, port_rate=rate, frame_len=args.frame_len, settle=0)
    cpu = tester.cpu_forwarded() - before
    bad = bool(tester.report(what, pairs(b), stats))
    if cpu:
        print('FAIL: the CPU forwarded %d packets' % cpu)
    if not tester.forwarding([a4, a6, *b]):
        print('FAIL: not every route forwards')
        bad = True
    return bad or bool(cpu)

def change(b):
    """The flows of the host as it is now run on while the switch takes the change in"""
    tester.load(pairs(b), rate, args.frame_len, None)
    tester.pw('test', 'start')
    tester.neighbours(b)
    time.sleep(args.wait)
    tester.pw('test', 'stop')

fail = 0
first, other, moved = there(1, 10), there(1, 11), there(0, 11)
tester.neighbours([a4, a6, *first], 'del')
tester.firewall(True)
try:
    tester.neighbours([a4, a6, *first])
    tester.run(pairs(first), seconds=1, port_rate=rate, frame_len=args.frame_len)
    fail |= counted('before', first)

    change(other)
    fail |= counted('another MAC', other)
    if not next_hop(other[0].mac) or next_hop(first[0].mac):
        print('FAIL: next hop entries: new MAC %s, old MAC %s' % (next_hop(other[0].mac), next_hop(first[0].mac)))
        fail = 1

    sw('cp /etc/config/network %s' % BACKUP)
    section = sw("uci show network | grep \"\\.vlan='200'\"").strip().split('.vlan=')[0]
    if not section:
        sys.exit('no bridge-vlan section for VLAN 200 in /etc/config/network')
    sw("uci add_list %s.ports='%s:t' && uci commit network && /etc/init.d/network reload" % (section, tester.PORTS[0]))
    time.sleep(10)
    tester.neighbours([a4, a6, *moved])	# a reload takes static neighbours with it
    change(moved)
    fail |= counted('on the other port', moved)
finally:
    tester.pw('test', 'stop')
    tester.neighbours([a4, a6, *first], 'del')
    tester.firewall(False)
    sw('test -e %s && mv %s /etc/config/network && /etc/init.d/network reload' % (BACKUP, BACKUP))
sys.exit(fail)
