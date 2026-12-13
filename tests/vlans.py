#!/usr/bin/env python3
"""vlans.py : the ASIC must route between many VLANs, each with a MAC of its own if asked

Adds VLANs to the switch, each with an IPv4 and an IPv6 prefix and a host
behind either port of a PacketWyrm tester, and sends from every VLAN to the
next, both ways: no frame may be lost or come twice. Then gives some of the
VLAN devices a MAC of their own and sends again, and puts the MACs back.

The VLANs go into /etc/config/network of the switch, which is put back at the
end, with the tables of the ASIC as full as they were before.

The default of 100 VLANs fits an RTL930x, which has 128 egress interfaces and
511 rows for prefixes, 4 for each VLAN here. With more, the flows into the
VLANs left without are reported as failed."""
import argparse, sys, time
import tester
from tester import Host, BRIDGE, PORTS
from testbed import sw

ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
ap.add_argument('--vlans', type=int, default=100)
ap.add_argument('--first', type=int, default=1001, help='ID of the first VLAN (default 1001)')
ap.add_argument('--ring', type=int, default=32, help='VLANs in one run of the tester, 4 flows each (default 32)')
ap.add_argument('--rate', type=float, default=9.0, help='Gbit/s per port (default 9)')
ap.add_argument('--seconds', type=int, default=20)
ap.add_argument('--macs', type=int, default=3, help='VLAN devices to give a MAC of their own (default 3)')
ap.add_argument('--keep', action='store_true', help='leave the VLANs on the switch')
args = ap.parse_args()
if args.vlans > 255 or args.ring * 4 > tester.MAX_FLOWS:
    sys.exit('at most 255 VLANs, and %d in a ring' % (tester.MAX_FLOWS // 4))

tester.need_tester()
N = range(1, args.vlans + 1)
vid = lambda i: args.first + i - 1
# two hosts in each VLAN and family: .10 behind port 0 of the tester, .20 behind port 1
H = {(fam, port, i): Host(port, vid(i), ('10.10.%d.%d' if fam == 4 else 'fd99:%x::%x') % (i, 10 + 10 * port), i)
     for fam in (4, 6) for port in (0, 1) for i in N}
BACKUP = '/etc/config/network.pre-vlantest'

def config():
    return ''.join('''
config bridge-vlan 'vt%d'
	option device '%s'
	option vlan '%d'
	option local '1'
	list ports '%s:t'
	list ports '%s:t'

config interface 'vt%dif'
	option proto 'static'
	option device '%s.%d'
	option ipaddr '10.10.%d.1'
	option netmask '255.255.255.0'
	list ip6addr 'fd99:%x::1/64'
''' % (i, BRIDGE, vid(i), PORTS[0], PORTS[1], i, BRIDGE, vid(i), i, i) for i in N)

def devices():
    return int(sw('ip -br addr | grep -c "^%s\\.[0-9]*@.*10\\.10\\..*fd99:"' % BRIDGE).strip() or 0)

def wait(what, test, seconds=180):
    end = time.time() + seconds
    while not test():
        if time.time() > end:
            sys.exit('timed out: ' + what)
        time.sleep(3)

def pairs(ids, fam):
    """From each VLAN to the next of the ring, from either port to the other"""
    out = []
    for k, i in enumerate(ids):
        j = ids[(k + 1) % len(ids)]
        out += [(H[fam, 0, i], H[fam, 1, j]), (H[fam, 1, i], H[fam, 0, j])]
    return out

def rings(what, ids, dmac=None):
    bad = []
    for s in range(0, len(ids), args.ring):
        part = ids[s:s + args.ring]
        if len(part) < 2:
            part = ids[-2:]
        for fam in (4, 6):
            p = pairs(part, fam)
            st = tester.run(p, seconds=args.seconds, port_rate=args.rate * 1e9, dmac=dmac)
            bad += tester.report('%s, IPv%d, VLAN %d..%d' % (what, fam, vid(part[0]), vid(part[-1])), p, st)
    return bad

def show(use, *names):
    print('  ' + ', '.join('%s %d/%s' % (n, use[n][0], use[n][1]) for n in names if n in use))

def set_macs(ids, mac):
    sw('sh -s', stdin=''.join('ip link set %s.%d address %s\n' % (BRIDGE, vid(i), mac(i)) for i in ids))
    time.sleep(2)
    # a new address takes the neighbours of the device with it, the static ones too
    tester.neighbours([h for (fam, port, i), h in H.items() if i in ids])

fail = 0
base = tester.usage()
if sw('[ -e %s ] && echo y' % BACKUP).strip():
    sys.exit('%s is on the switch: an earlier run did not finish. Move it back to /etc/config/network first' % BACKUP)
sw('cp /etc/config/network %s && cat >> /etc/config/network && /etc/init.d/network reload' % BACKUP, stdin=config())
try:
    wait('the VLAN devices did not come up', lambda: devices() >= args.vlans)
    tester.firewall(True)
    tester.neighbours(H.values())
    ids = list(N)
    if rings('%d VLANs' % args.vlans, ids):
        fail = 1
    use = tester.usage()
    show(use, 'egress_interfaces', 'source_macs', 'router_macs', 'prefix_rows', 'host_routes', 'next_hops')
    if 'source_macs' in use and use['source_macs'][0] != base['source_macs'][0]:
        print('FAIL: VLAN devices with the MAC of the bridge took source MAC entries of their own')
        fail = 1

    if args.macs and 'source_macs' in use:
        own = ids[:args.macs]
        part = ids[:max(args.macs + 2, 4)][:args.ring]
        bridge_mac = tester.switch_mac()
        new = lambda i: '02:11:22:33:%02x:%02x' % (i >> 8, i & 255)
        set_macs(own, new)
        if rings('%d VLANs with a MAC of their own' % len(own), part,
                 dmac=lambda h: new(h.vlan - args.first + 1) if h.vlan - args.first + 1 in own else bridge_mac):
            fail = 1
        use2 = tester.usage()
        show(use2, 'source_macs', 'router_macs')
        if use2['source_macs'][0] != use['source_macs'][0] + len(own):
            print('FAIL: expected %d source MAC entries more' % len(own))
            fail = 1
        set_macs(own, lambda i: bridge_mac)
        if rings('MACs back', part):
            fail = 1
        use2 = tester.usage()
        show(use2, 'source_macs', 'router_macs')
        if use2['source_macs'][0] != use['source_macs'][0]:
            print('FAIL: source MAC entries left behind')
            fail = 1
finally:
    tester.pw('test', 'stop')
    if not args.keep:
        tester.firewall(False)
        sw('mv %s /etc/config/network && /etc/init.d/network reload' % BACKUP)
        wait('the VLAN devices did not go away', lambda: devices() == 0)
        time.sleep(5)

if not args.keep:
    use = tester.usage()
    left = [n for n in ('egress_interfaces', 'source_macs', 'router_macs', 'prefix_rows', 'next_hops')
            if n in use and use[n][0] > base[n][0]]
    if left:
        print('FAIL: left in the tables after the VLANs went: ' + ', '.join('%s %d, was %d' % (n, use[n][0], base[n][0]) for n in left))
        fail = 1
    else:
        print('tables as before')
sys.exit(fail)
