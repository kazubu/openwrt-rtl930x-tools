#!/usr/bin/env python3
"""aclfill.py : hundreds of ACL rules, and a new one that goes in front of them

Puts drop rules for hundreds of UDP ports on the first port of the tester,
each with a priority of its own, while a PacketWyrm tester sends flows through
the switch: four that no rule is for, and one that a rule in the middle drops.

- With the rules in place the flow they are for must not arrive, and the
  others must lose no frame.
- A rule with a priority before all of them does not fit behind them, so the
  driver takes every rule out and writes them back in order. While it does,
  frames pass that a missing rule would have dropped: the test counts how
  many of the dropped flow arrive and how long the rules took. The other
  flows must lose no frame meanwhile, and afterwards the rule must drop again
  and have counted every frame it dropped.
- More rules than the blocks hold: the hardware takes what fits, the rest is
  refused, and the flows go on as before.
- With the rules gone the rows must be free again.

  aclfill.py [--rules N] [--rate GBIT] [--seconds N]"""
import argparse, json, sys, time
import tester
from tester import Host
from testbed import sw

ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
ap.add_argument('--rules', type=int, default=700, help='rules before the one that goes in front (default 700)')
ap.add_argument('--rate', type=float, default=9.5, help='Gbit/s per port, both directions at once (default 9.5)')
ap.add_argument('--seconds', type=int, default=5)
ap.add_argument('--frame-len', type=int, default=512)
args = ap.parse_args()

tester.need_tester()
rate = args.rate * 1e9
dev = tester.PORTS[0]
FIRST_PREF, FIRST_PORT = 1000, 10000
target = args.rules // 2		# the rule whose flow the tester sends
MORE = 1500				# rules on top, more than the blocks have rows for
SLACK = 64				# frames on their way while a counter is read, or its rule is moved
a4, b4 = Host(0, 100, '192.168.100.10', 10), Host(1, 200, '192.168.200.10', 10)
a6, b6 = Host(0, 100, 'fd88:100::10', 10), Host(1, 200, 'fd88:200::10', 10)
hosts = [a4, b4, a6, b6]
pairs = [(a4, b4), (b4, a4), (a6, b6), (b6, a6), (a4, b4)]
ports = [(None, None)] * 4 + [(None, FIRST_PORT + target)]

def rows():
    out = sw('cat /sys/kernel/debug/realtek_otto_acl/usage')
    return sum(int(l.split()[1]) for l in out.splitlines()[1:] if l.split())

def rule(n):
    return 'filter add dev %s ingress pref %d protocol ip flower skip_sw ip_proto udp dst_port %d action drop\n' % (
        dev, FIRST_PREF + n, FIRST_PORT + n)

def add(first, last):
    """Adds the rules first..last-1 and returns the seconds it took"""
    start = time.time()
    sw('tc -force -batch - 2>/dev/null', stdin=''.join(rule(n) for n in range(first, last)))
    return time.time() - start

def dropped_by_rule():
    out = sw('tc -s filter show dev %s ingress pref %d' % (dev, FIRST_PREF + target))
    return int(out.split('Sent hardware ')[1].split(' pkt')[0].split()[-1]) if 'Sent hardware ' in out else -1

def send(what, drops=True):
    """A counted run: the four flows lose nothing, the fifth arrives only without its rule"""
    stats = tester.run(pairs, seconds=args.seconds, port_rate=rate, frame_len=args.frame_len, settle=0, ports=ports)
    note = []
    if not all(tester.passed(s) for s in stats[:4]):
        note.append('flows without a rule lost %d frames' % sum(s['lost'] + (s['rx_frames'] == 0) for s in stats[:4]))
    t = stats[4]
    if drops and t['rx_frames']:
        note.append('%d of %d frames passed their rule' % (t['rx_frames'], t['tx_frames']))
    if not drops and not tester.passed(t):
        note.append('the flow without its rule lost frames')
    print('%-44s %s' % (what, 'FAIL: ' + '; '.join(note) if note else 'ok'))
    return bool(note), stats

fail = 0
tester.neighbours(hosts, 'del')
tester.firewall(True)
sw('tc qdisc del dev %s clsact 2>/dev/null' % dev)
free = rows()
try:
    tester.neighbours(hosts)
    tester.run(pairs[:4], seconds=1, port_rate=rate, frame_len=args.frame_len)
    bad, _ = send('no rule', drops=False)
    fail |= bad

    sw('tc qdisc add dev %s clsact' % dev)
    took = add(0, args.rules)
    used = rows() - free
    print('%-44s %s' % ('%d rules in %.1f s' % (args.rules, took), 'ok' if used == args.rules else 'FAIL: %d rows taken' % used))
    fail |= used != args.rules
    counted = dropped_by_rule()
    bad, stats = send('%d rules' % args.rules)
    fail |= bad
    counted = dropped_by_rule() - counted
    if abs(counted - stats[4]['tx_frames']) > SLACK:
        print('FAIL: the rule counted %d of the %d frames it dropped' % (counted, stats[4]['tx_frames']))
        fail = 1

    # a rule in front of all the others, under the flows
    tester.load(pairs, rate, args.frame_len, None, ports)
    counted = dropped_by_rule()
    tester.pw('test', 'start')
    time.sleep(2)
    start = time.time()
    err = sw('tc filter add dev %s ingress pref %d protocol ip flower skip_sw ip_proto udp dst_port 9 action drop 2>&1' % (dev, FIRST_PREF - 1)).strip()
    took = time.time() - start
    time.sleep(2)
    tester.pw('test', 'stop')
    flows = {x['id']: x for x in json.loads(tester.pw('flow', 'stats', '--json'))['flows']}
    stats = [flows[i + 1] for i in range(len(pairs))]
    leak, sent = stats[4]['rx_frames'], stats[4]['tx_frames']
    note = []
    if err:
        note.append(err)
    if not all(tester.passed(s) for s in stats[:4]):
        note.append('flows without a rule lost %d frames' % sum(s['lost'] for s in stats[:4]))
    counted = dropped_by_rule() - counted
    if abs(counted - (sent - leak)) > SLACK:
        note.append('the rule counted %d of the %d frames it dropped' % (counted, sent - leak))
    if rows() - free != args.rules + 1:
        note.append('%d rows taken' % (rows() - free))
    print('%-44s %s' % ('a rule in front of them, in %.1f s' % took, 'FAIL: ' + '; '.join(note) if note else
                        'ok (%d frames passed their rule meanwhile, %.0f ms of the flow)' % (leak, 1000.0 * leak * 4.5 / max(sent, 1))))
    fail |= bool(note)
    bad, _ = send('%d rules in their new order' % (args.rules + 1))
    fail |= bad

    # more than there is room for
    add(args.rules, args.rules + MORE)
    used = rows() - free
    in_hw = sw('tc filter show dev %s ingress | grep -c " in_hw"' % dev).strip()
    print('%-44s %s' % ('%d more rules: %d rows taken, %d refused' % (MORE, used, args.rules + 1 + MORE - used),
                        'ok' if int(in_hw) == used < args.rules + 1 + MORE else 'FAIL: %s rules in hardware' % in_hw))
    fail |= not int(in_hw) == used < args.rules + 1 + MORE
    bad, _ = send('with the blocks full')
    fail |= bad
finally:
    tester.pw('test', 'stop')
    start = time.time()
    sw('tc qdisc del dev %s clsact 2>/dev/null' % dev)
    print('%-44s %s' % ('rules gone in %.1f s' % (time.time() - start), 'ok' if rows() == free else 'FAIL: %d rows still taken' % (rows() - free)))
    fail |= rows() != free
    tester.neighbours(hosts, 'del')
    tester.firewall(False)
sys.exit(fail)
