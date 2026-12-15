#!/usr/bin/env python3
"""alone.py : the ASIC must route to a port that is in no bridge

The second port of the tester leaves the bridge and gets VLAN 200 as a VLAN
device of its own, with its own MAC for the hosts to route through. Nothing
learns a MAC on such a port: the driver writes the L2 entry of a next hop
itself. A PacketWyrm tester sends IPv4 and IPv6 both ways between VLAN 100 on
the bridge and that port: none may be lost or come twice. Then the port goes
back into the bridge, where the switch learns the MAC again, and the same
flows must pass as before.

The change goes into /etc/config/network of the switch, which is put back."""
import argparse, sys, time
import tester
from tester import Host
from testbed import ENV, sw

BACKUP = '/etc/config/network.pre-alonetest'
FDB = '/sys/kernel/debug/realtek_otto_fdb/fdb'

ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
ap.add_argument('--rate', type=float, default=9.5, help='Gbit/s per port, both directions at once (default 9.5)')
ap.add_argument('--seconds', type=int, default=10)
ap.add_argument('--frame-len', type=int, default=512)
args = ap.parse_args()

tester.need_tester()
if sw('test -e %s && echo there' % BACKUP).strip():
    sys.exit('%s is on the switch: an earlier run did not finish. Move it back to /etc/config/network first' % BACKUP)
port = tester.PORTS[1]
alone = '%s.200' % port
a4, b4 = Host(0, 100, '192.168.100.10', 10), Host(1, 200, '192.168.200.10', 10)
a6, b6 = Host(0, 100, 'fd88:100::10', 10), Host(1, 200, 'fd88:200::10', 10)
hosts = [a4, b4, a6, b6]
pairs = [(a4, b4), (b4, a4), (a6, b6), (b6, a6)]

def static(mac):
    """Whether the L2 entry of a MAC is one the driver wrote"""
    lines = sw('cat ' + FDB).splitlines()
    return any('mac ' + mac in l and ' static' in lines[i + 1] for i, l in enumerate(lines[:-1]))

def send(what, dmac=None):
    tester.neighbours(hosts)
    stats = tester.run(pairs, seconds=args.seconds, port_rate=args.rate * 1e9, frame_len=args.frame_len, dmac=dmac)
    return bool(tester.report(what, pairs, stats))

fail = 0
tester.neighbours(hosts, 'del')
tester.firewall(True)
try:
    # the section of VLAN 200 in the bridge goes, and its interface moves to the port
    sw('cp /etc/config/network %s' % BACKUP)
    section = sw("uci show network | grep \"\\.vlan='200'\"").strip().split('.vlan=')[0]
    iface = sw("uci show network | grep \"\\.device='%s'\"" % b4.dev).strip().split('.device=')[0]
    if not section or not iface:
        sys.exit('no bridge-vlan section or no interface for VLAN 200 in /etc/config/network')
    sw('uci delete %s && uci set %s.device=%s && uci commit network && /etc/init.d/network reload' % (section, iface, alone))
    end = time.time() + 60
    while not sw('ip -4 addr show dev %s 2>/dev/null | grep inet' % alone).strip():
        if time.time() > end:
            sys.exit('%s did not come up' % alone)
        time.sleep(2)
    mac = {0: tester.switch_mac(), 1: sw('cat /sys/class/net/%s/address' % alone).strip()}
    for h in (b4, b6):
        h.dev = alone
    fail |= send('to a port in no bridge, %g Gbit/s per port, %d s' % (args.rate, args.seconds), lambda s: mac[s.port])
    if not static(b4.mac):
        print('FAIL: the L2 entry of %s is not static' % b4.mac)
        fail = 1
    tester.neighbours(hosts, 'del')
    for h in (b4, b6):
        h.dev = '%s.200' % ENV['SW_BRIDGE']
    sw('mv %s /etc/config/network && /etc/init.d/network reload' % BACKUP)
    end = time.time() + 60
    while not sw('ip -4 addr show dev %s 2>/dev/null | grep inet' % b4.dev).strip():
        if time.time() > end:
            sys.exit('%s did not come back' % b4.dev)
        time.sleep(2)
    fail |= send('back in the bridge')
    if static(b4.mac):
        print('FAIL: the L2 entry of %s is still static' % b4.mac)
        fail = 1
finally:
    tester.pw('test', 'stop')
    tester.neighbours(hosts, 'del')
    tester.firewall(False)
    sw('test -e %s && mv %s /etc/config/network && /etc/init.d/network reload' % (BACKUP, BACKUP))
sys.exit(fail)
