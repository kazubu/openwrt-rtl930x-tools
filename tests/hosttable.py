#!/usr/bin/env python3
"""Host table test: adds IPv6 /128 and IPv4 /32 routes and reports how many
the switch put in its host table, how many fell back to the prefix table, and
how many entries it moved to make room. Then removes them and checks that the
table is as it was.

  hosttable.py [--v6 N] [--v4 N] [--dense BUCKETS] [--min-host N]

--dense picks IPv6 addresses that all hash into the first BUCKETS buckets of
both halves of the RTL930x host table, 2 * 2 * BUCKETS places for them, so that
a few hundred routes fill their buckets the way a full table would. --min-host
makes fewer IPv6 routes in the host table than N a failure.

With --tester a PacketWyrm tester takes the place of the namespaces, and
sends through the first routes while the others are added and again while
they are removed: an entry that moves to make room must not lose a frame."""
import argparse, ipaddress, random, subprocess, sys
from testbed import *

def pick(v, shift, bits):
    return (v >> shift) & ((1 << bits) - 1)

def hash4(ip, alg):
    r = [pick(ip, 27, 5), pick(ip, 18, 9), pick(ip, 9, 9), pick(ip, 0, 9)]
    if not alg:
        return r[0] ^ r[1] ^ r[2] ^ r[3]
    s0 = r[0] + r[1] + r[2]
    s1 = (s0 & 0x1ff) + ((s0 >> 9) & 0x1ff)
    return ((s1 & 0x1ff) + ((s1 >> 9) & 0x1ff)) ^ r[3]

def hash6(addr, alg):
    """The bucket of an address in the half of the table that uses @alg, as otto_l3_930x_hash6()"""
    b = addr.packed
    h = b[0] >> 6
    for bit in range(2, 96, 9):
        byte = bit // 8
        w = b[byte] << 8
        if byte + 1 < 12:
            w |= b[byte + 1]
        h ^= (w >> (7 - bit % 8)) & 0x1ff
    return (h ^ hash4(int.from_bytes(b[12:], 'big'), alg)) & 0x1ff

ap = argparse.ArgumentParser()
ap.add_argument('--v6', type=int, default=300)
ap.add_argument('--v4', type=int, default=0)
ap.add_argument('--dense', type=int, default=0)
ap.add_argument('--min-host', type=int, default=0)
ap.add_argument('--seed', type=int, default=11)
ap.add_argument('--tester', action='store_true')
ap.add_argument('--seconds', type=int, default=20, help='with --tester: how long the flows run (default 20)')
ap.add_argument('--rate', type=float, default=1, help='with --tester: Gbit/s per port (default 1)')
args = ap.parse_args()

rnd = random.Random(args.seed)
v6 = []
while len(v6) < args.v6:
    a = ipaddress.IPv6Address((0xfd99 << 112) | rnd.getrandbits(32 if args.dense else 112))
    if not args.dense or (hash6(a, 0) < args.dense and hash6(a, 1) < args.dense):
        v6.append(a)
v4 = ['10.%d.%d.%d' % (rnd.randrange(256), rnd.randrange(256), rnd.randrange(1, 255)) for i in range(args.v4)]

dev = VLANDEV[200]
add = ''.join(f'route add {a}/128 via {A6["dst"]} dev {dev}\n' for a in v6) + \
      ''.join(f'route add {a}/32 via {A4["dst"]} dev {dev}\n' for a in v4)
sw('cat > /tmp/hosttable.add', stdin=add)
sw('cat > /tmp/hosttable.del', stdin=add.replace('route add', 'route del'))

L3 = '/sys/kernel/debug/realtek_otto_l3'
def usage():
    return ' '.join(l for l in sw(f'cat {L3}/usage').splitlines() if l.split()[0] in ('host_slots', 'host_routes'))

COUNT = f'''M=$(cat {L3}/host_moves); T=$(cut -d" " -f1 /proc/uptime)
ip -force -batch /tmp/hosttable.add 2>&1 | head -3
T=$(awk "BEGIN {{ print $(cut -d" " -f1 /proc/uptime) - $T }}"); sleep 2
R={L3}/routes
echo "$(grep -c "^host .* fd99:" $R) $(grep -c "^prefix .* fd99:" $R) $(grep "fd99:" $R | grep -c " fwd ")" \\
     "$(grep -cE "^host .* 10\\.[0-9.]*/32 " $R) $(grep -cE "^prefix .* 10\\.[0-9.]*/32 " $R)" \\
     "$(( $(cat {L3}/host_moves) - M )) $T"
'''
DEL = 'ip -force -batch /tmp/hosttable.del 2>&1 | head -3; sleep 1'
bad = []

def with_tester():
    """Adds and removes the routes with flows through the first of them. Returns the counts."""
    import tester
    tester.need_tester()
    a4, b4 = tester.Host(0, 100, A4['src'], 2), tester.Host(1, 200, A4['dst'], 2)
    a6, b6 = tester.Host(0, 100, A6['src'], 2), tester.Host(1, 200, A6['dst'], 2)
    hosts = [a4, b4, a6, b6]
    first = add.splitlines(True)
    first = first[:48] + first[len(v6):len(v6) + 16]
    sw('cat > /tmp/hosttable.first', stdin=''.join(first))
    pairs = [(a6, tester.Host(1, 200, str(d), 2)) for d in v6[:48]] + \
            [(a4, tester.Host(1, 200, d, 2)) for d in v4[:16]] + [(b4, a4), (b6, a6)]

    def send(what, script):
        proc = subprocess.Popen([HERE + '/sw.sh', 'sleep 2\n' + script], stdout=subprocess.PIPE, text=True)
        cpu = tester.cpu_forwarded()
        stats = tester.run(pairs, seconds=args.seconds, port_rate=args.rate * 1e9, settle=0)
        if proc.poll() is None:
            bad.append('the flows ended before the routes were all %s: give more --seconds' % what)
        out = proc.communicate()[0]
        if tester.report('%d flows while the routes are %s' % (len(pairs), what), pairs, stats):
            bad.append('frames lost while the routes were ' + what)
        if tester.cpu_forwarded() != cpu:
            bad.append('the CPU forwarded %d packets while the routes were %s' % (tester.cpu_forwarded() - cpu, what))
        return out

    tester.neighbours(hosts, 'del')
    tester.firewall(True)
    try:
        tester.neighbours(hosts)
        sw('ip -force -batch /tmp/hosttable.first 2>&1 | head -3')
        if tester.report('the first routes', pairs, tester.run(pairs, seconds=2, port_rate=1e8)):
            bad.append('frames lost before any route moved')
        # the first routes are there already: adding them again fails, and is not worth a line
        out = send('added', COUNT.replace('2>&1 | head -3', '>/dev/null 2>&1'))
        sw("grep -vxFf /tmp/hosttable.first /tmp/hosttable.add | sed 's/route add/route del/' > /tmp/hosttable.rest")
        send('removed', 'ip -force -batch /tmp/hosttable.rest 2>&1 | head -3')
    finally:
        tester.pw('test', 'stop')
        # most are gone, and head would end ip at its third complaint
        sw('ip -force -batch /tmp/hosttable.del >/dev/null 2>&1; sleep 1')
        tester.neighbours(hosts, 'del')
        tester.firewall(False)
    return out

before = usage()
if args.tester:
    out = with_tester()
else:
    out = sw(f'''ping -c1 -W1 {A4["dst"]} >/dev/null; ping -6 -c1 -W1 {A6["dst"]} >/dev/null
''' + COUNT + DEL)
h6, p6, fwd6, h4, p4, moves, secs = out.split()[-7:]
after = usage()

print(f'IPv6: {args.v6} routes, {h6} in the host table, {p6} in the prefix table, {fwd6} forwarded by the ASIC')
if args.v4:
    print(f'IPv4: {args.v4} routes, {h4} in the host table, {p4} in the prefix table')
print(f'{moves} entries moved, {secs} s to add')
if int(h6) < (args.min_host or 0):
    bad.append(f'fewer than {args.min_host} IPv6 routes in the host table')
if int(h6) + int(p6) != args.v6 and int(p6) == 0:
    bad.append('routes missing from the hardware though the prefix table was not used')
if before != after:
    bad.append(f'table not as before: {before} -> {after}')
print('ok' if not bad else 'FAIL: ' + '; '.join(bad))
sys.exit(1 if bad else 0)
