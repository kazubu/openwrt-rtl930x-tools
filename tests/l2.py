#!/usr/bin/env python3
"""l2.py : the switch must bridge frames of every length at the rate of the ports

A PacketWyrm tester sends both ways between two hosts in one VLAN, which the
two ports get for the test: it goes into /etc/config/network of the switch,
which is put back at the end. First the shortest frame there is, 64 bytes on
the wire with its tag and FCS: it has no room for the tester's header, so all
that is known of it is how many arrived. Then longer frames, with a sequence
number each: none may be lost or come twice.

  l2.py [--load PERCENT] [--seconds N] [--vlan VID]"""
import argparse, sys, time
import tester
from tester import Host
from testbed import ENV, sw

BACKUP = '/etc/config/network.pre-l2test'

ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
ap.add_argument('--load', type=float, default=99, help='percent of what a 10 Gbit/s port carries, both directions at once (default 99)')
ap.add_argument('--seconds', type=int, default=5, help='for each length (default 5)')
ap.add_argument('--vlan', type=int, default=300, help='a VLAN the switch does not have (default 300)')
args = ap.parse_args()

tester.need_tester()
if sw('test -e %s && echo there' % BACKUP).strip():
    sys.exit('%s is on the switch: an earlier run did not finish. Move it back to /etc/config/network first' % BACKUP)
if sw("uci show network | grep -x \"network\\..*\\.vlan='%d'\"" % args.vlan).strip():
    sys.exit('the switch has VLAN %d: name another with --vlan' % args.vlan)
a, b = Host(0, args.vlan, '10.30.0.1', 1), Host(1, args.vlan, '10.30.0.2', 1)
pairs = [(a, b), (b, a)]
to = {a: b.mac, b: a.mac}

def rate(length):
    """Bits of frames in a second at the load asked for: every frame has an FCS of 4
    bytes, and 20 bytes of preamble and gap, that the tester does not count"""
    first, last = (length, length) if isinstance(length, int) else length[:2]
    return 10e9 * args.load / 100 * (first + last) / (first + last + 48)

def send(what, length, raw=False):
    stats = tester.run(pairs, seconds=args.seconds, port_rate=rate(length), frame_len=length, settle=0,
                       dmac=lambda s: to[s], raw=raw)
    return bool(tester.report(what, pairs, stats))

fail = 0
try:
    sw('cp /etc/config/network %s && cat >> /etc/config/network && /etc/init.d/network reload' % BACKUP,
       stdin="\nconfig bridge-vlan 'l2test'\n\toption device '%s'\n\toption vlan '%d'\n%s" % (
           ENV['SW_BRIDGE'], args.vlan, ''.join("\tlist ports '%s:t'\n" % p for p in tester.PORTS)))
    # until the ports have the VLAN, and the switch has learned where the two are
    end = time.time() + 60
    while not all(tester.passed(s) for s in tester.run(pairs, seconds=1, port_rate=1e7, settle=0, dmac=lambda s: to[s])):
        if time.time() > end:
            sys.exit('nothing arrives in VLAN %d' % args.vlan)
        time.sleep(3)
    fail |= send('64 bytes on the wire, counted only', 60, raw=True)
    for length in (78, 128, 256, 512, 1024, 1518):
        fail |= send('%d bytes' % length, length)
    fail |= send('78 to 1518 bytes mixed', (78, 1518, 1))
finally:
    tester.pw('test', 'stop')
    sw('test -e %s && mv %s /etc/config/network && /etc/init.d/network reload' % (BACKUP, BACKUP))
sys.exit(fail)
