#!/usr/bin/env python3
"""churn.py : routes that come and go must not disturb the ones that stay

Fills the prefix table of the switch nearly to its end, and sends through
routes all over it with a PacketWyrm tester, while other routes are added and
removed. The rows of the table are in the order of the prefix lengths, so a
route that comes or goes moves others: an IPv6 route the IPv4 routes next to
the IPv6 ones, an IPv4 route with a long prefix nearly every IPv4 route. No
frame may be lost while they move.

Some flows go to a /24 inside a /16 that leads the other way: they are lost
if the /16 is ever matched first.

  churn.py [--seconds N] [--rate GBIT] [--v6 N] [--v4 N]"""
import argparse, subprocess, sys, time
import tester
from tester import Host
from testbed import HERE, sw

ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
ap.add_argument('--seconds', type=int, default=20, help='for each kind of change (default 20)')
ap.add_argument('--rate', type=float, default=1, help='Gbit/s per port (default 1)')
ap.add_argument('--v6', type=int, default=12, help='IPv6 routes that come and go (default 12)')
ap.add_argument('--v4', type=int, default=4, help='IPv4 routes that come and go (default 4)')
args = ap.parse_args()

tester.need_tester()
a4, b4 = Host(0, 100, '192.168.100.10', 10), Host(1, 200, '192.168.200.10', 10)
a6, b6 = Host(0, 100, 'fd88:100::10', 10), Host(1, 200, 'fd88:200::10', 10)
hosts = [a4, b4, a6, b6]
back = [(b4, a4), (b6, a6)]	# they keep the MACs of the hosts in the switch

def behind(addr):
    """A destination that the switch reaches through the host behind port 1"""
    return Host(1, 200, addr, 10)

short = ['11.%d.0.0/16' % i for i in range(40)]		# at the end of the IPv4 rows
inner = ['12.%d.5.0/24' % i for i in range(16)]		# each inside a /16 that leads back
outer = ['12.%d.0.0/16' % i for i in range(16)]
stable6 = ['fd60:%x::/64' % i for i in range(1, 9)]
come6 = ['fd70:%x::/64' % i for i in range(1, args.v6 + 1)]
come4 = ['13.0.%d.128/25' % i for i in range(args.v4)]

def batch(lines, fam='-4', quiet=False):
    out = sw('ip %s -force -batch - 2>&1' % fam, stdin='\n'.join(lines) + '\n').strip()
    if out and not quiet:
        print('ip: ' + out[:300])

def prefix_routes():
    return sum(1 for l in sw('cat ' + tester.ROUTES).splitlines() if l.startswith('prefix'))

def changes(routes, fam, gw, seconds):
    """Adds the routes one by one and removes them again, over and over, on the
    switch. Returns the process; its output is the number of rounds."""
    script = '''end=$(($(date +%%s) + %d)); n=0
while [ $(date +%%s) -lt $end ]; do
	for r in %s; do ip %s route add $r via %s; done
	for r in %s; do ip %s route del $r; done
	n=$((n + 1))
done 2>/dev/null; echo $n''' % (seconds, ' '.join(routes), fam, gw, ' '.join(reversed(routes)), fam)
    return subprocess.Popen([HERE + '/sw.sh', script], stdout=subprocess.PIPE, text=True)

fail = 0
tester.neighbours(hosts, 'del')
tester.firewall(True)
before = tester.usage()
fill = []
try:
    tester.neighbours(hosts)
    if tester.report('no routes yet', [(a4, b4), (a6, b6)] + back,
                     tester.run([(a4, b4), (a6, b6)] + back, seconds=2, port_rate=1e8)):
        sys.exit('no traffic through the switch')

    used, size = before['prefix_rows']
    room = size - used - 3 * (len(stable6) + len(come6)) - len(short + inner + outer + come4)
    fill = ['10.%d.%d.0/24' % (i // 256, i % 256) for i in range(room)]
    batch(['route add %s via %s' % (r, b4.addr) for r in fill + short + inner] +
          ['route add %s via %s' % (r, a4.addr) for r in outer])
    batch(['route add %s via %s' % (r, b6.addr) for r in stable6], '-6')
    want = prefix_routes()
    full = tester.usage()['prefix_rows'][0]
    print('%d of %d prefix rows in use, %d more while routes come' % (full, size, 3 * len(come6) + len(come4)))

    v4 = [behind(r.split('/')[0][:-1] + '1') for r in short + inner + fill[:4] + fill[-4:]]
    v6 = [behind(r.split('/')[0] + '1') for r in stable6]
    pairs = [(a4, d) for d in v4] + [(a6, d) for d in v6] + back

    def send(what, routes=None, fam='-4', gw=None):
        global fail
        proc = changes(routes, fam, gw, args.seconds) if routes else None
        cpu = tester.cpu_forwarded()
        stats = tester.run(pairs, seconds=args.seconds + 2, port_rate=args.rate * 1e9, settle=0)
        cpu = tester.cpu_forwarded() - cpu
        if proc:
            what += ', %s rounds' % proc.communicate()[0].strip()
        if tester.report(what, pairs, stats):
            fail = 1
        if cpu:
            print('FAIL: the CPU forwarded %d packets' % cpu)
            fail = 1
        if prefix_routes() != want:
            print('FAIL: %d prefix routes, %d before' % (prefix_routes(), want))
            fail = 1

    send('table full, nothing changes')
    send('%d IPv6 routes come and go' % len(come6), come6, '-6', b6.addr)
    send('%d IPv4 /25 routes come and go' % len(come4), come4, '-4', b4.addr)
finally:
    tester.pw('test', 'stop')
    batch(['route del ' + r for r in fill + short + inner + outer])
    batch(['route del ' + r for r in stable6], '-6')
    batch(['route del ' + r for r in come4], quiet=True)	# gone unless a round was cut short
    batch(['route del ' + r for r in come6], '-6', quiet=True)
    tester.neighbours(hosts, 'del')
    tester.firewall(False)
after = tester.usage()
diff = {k: (before[k][0], after[k][0]) for k in before if before[k] != after[k] and k != 'host_moves'}
if diff:
    print('FAIL: tables not as before: %s' % diff)
    fail = 1
sys.exit(fail)
