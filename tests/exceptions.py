#!/usr/bin/env python3
"""exceptions.py : what the ASIC must not route goes to the CPU and hurts nothing

A PacketWyrm tester sends IPv4 and IPv6 both ways between VLAN 100 and VLAN
200, and next to these flows one more of each family that the switch must not
route itself:

- with a TTL or hop limit of 1 or 0: the kernel answers that the time is
  exceeded and drops the frame;
- to an address of the switch;
- to an address in VLAN 200 that no host has: the kernel asks for it in vain.

None of these frames may arrive. All of them reach the CPU, at the rate they
are sent with, far more than it can take: the flows the ASIC routes must lose
no frame, and the switch must still answer. A TTL of 2 is enough to be routed
once: those frames must all arrive."""
import argparse, copy, sys
import tester
from tester import Host
from testbed import sw

ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
ap.add_argument('--rate', type=float, default=9.5, help='Gbit/s per port, both directions at once (default 9.5)')
ap.add_argument('--seconds', type=int, default=5)
ap.add_argument('--frame-len', type=int, default=512)
args = ap.parse_args()

tester.need_tester()
rate = args.rate * 1e9
a4, b4 = Host(0, 100, '192.168.100.10', 10), Host(1, 200, '192.168.200.10', 10)
a6, b6 = Host(0, 100, 'fd88:100::10', 10), Host(1, 200, 'fd88:200::10', 10)
hosts = [a4, b4, a6, b6]
routed = [(a4, b4), (b4, a4), (a6, b6), (b6, a6)]

def ttl(n):
    x4, x6 = copy.copy(a4), copy.copy(a6)
    x4.ttl = x6.ttl = n
    return [(x4, b4), (x6, b6)]

def to(v4, v6):
    return [(a4, Host(1, 200, v4, 99)), (a6, Host(1, 200, v6, 99))]

def time_exceeded():
    out = sw("awk '/^Icmp:/ { if (!n) { n = split($0, name) } else for (i = 2; i <= n; i++) if (name[i] == \"OutTimeExcds\") print $i }' /proc/net/snmp;"
             "awk '$1 == \"Icmp6OutTimeExcds\" { print $2 }' /proc/net/snmp6").split()
    return int(out[0]) + int(out[1])

# name, the two flows, whether their frames arrive, whether the kernel must answer that the time is exceeded
CASES = [
 ('TTL 2', ttl(2), True, False),
 ('TTL 1', ttl(1), False, True),
 ('TTL 0', ttl(0), False, False),
 ('to the switch itself', to('192.168.200.1', 'fd88:200::1'), False, False),
 ('to a host that is not there', to('192.168.200.99', 'fd88:200::99'), False, False),
]

fail = 0
tester.neighbours(hosts, 'del')
tester.firewall(True)
try:
    tester.neighbours(hosts)
    tester.run(routed, seconds=1, port_rate=rate, frame_len=args.frame_len)
    for name, extra, arrive, answer in CASES:
        answered, cpu = time_exceeded(), tester.cpu_forwarded()
        stats = tester.run(routed + extra, seconds=args.seconds, port_rate=rate, frame_len=args.frame_len, settle=0)
        cpu = tester.cpu_forwarded() - cpu
        bad = not all(tester.passed(s) for s in stats[:4])
        note = []
        for s in stats[4:]:
            if arrive != (s['rx_frames'] == s['tx_frames'] and s['tx_frames'] > 0) or (not arrive and s['rx_frames']):
                note.append('%d of %d arrived' % (s['rx_frames'], s['tx_frames']))
        # The kernel takes frames for a host it has no neighbour for and drops them once
        # nothing answered: the firewall counts those as forwarded
        if cpu and name != 'to a host that is not there':
            note.append('the CPU forwarded %d' % cpu)
        if answer and time_exceeded() == answered:
            note.append('no time exceeded answer')
        if 'load average' not in sw('uptime'):
            note.append('the switch does not answer')
        print('%-28s %s' % (name, 'FAIL: ' + '; '.join(note + ['routed flows lost frames'] * bad) if note or bad else
                            'ok (%d frames to the CPU, %d routed next to them, 0 lost)' % (
                                0 if arrive else sum(s['tx_frames'] for s in stats[4:]), sum(s['tx_frames'] for s in stats[:4]))))
        fail |= bad or bool(note)
finally:
    tester.pw('test', 'stop')
    tester.neighbours(hosts, 'del')
    tester.firewall(False)
sys.exit(fail)
