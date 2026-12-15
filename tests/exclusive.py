#!/usr/bin/env python3
"""What a port does to all its frames and the ACL rules must keep apart: a
port that limits its broadcast frames takes no rule that could match one, a
port that samples its frames takes no rule at all, and the other way round.

A rule on the bridge is a rule of every port. A rule on a VLAN device matches
frames for the MAC of that device, or on egress the ones the switch routed, so
it stands next to a broadcast limit, but not next to a sampler, which copies
whatever a rule does with the frame. Needs no traffic.
Usage: exclusive.py [case name ...]"""
import sys
from testbed import *

P1, P2 = (ENV.get('PW_PORTS') or ENV.get('SW_PORTS') or 'lan2 lan3').split()[:2]
BR = ENV['SW_BRIDGE']
IN, OUT = VLANDEV[100], VLANDEV[200] + ' egress'
DEVS = [P1, P2, BR, VLANDEV[100], VLANDEV[200]]

STORM = ('all', 'skip_sw dst_mac ff:ff:ff:ff:ff:ff action police pkts_rate 1000 pkts_burst 100 conform-exceed drop/ok')
SAMPLE = ('all', 'skip_sw action sample rate 100 group 1')
RULE = ('ip', 'ip_proto udp dst_port 9 action drop')
UNICAST = ('ip', 'dst_mac 02:00:00:00:00:01 ip_proto udp dst_port 9 action drop')

# name, then steps: ('add', device, rule, whether the hardware takes it) or ('del', device)
CASES = [
 ('storm-then-port-rule', [('add', P1, STORM, True), ('add', P1, RULE, False), ('add', P2, RULE, True)]),
 ('storm-then-bridge-rule', [('add', P1, STORM, True), ('add', BR, RULE, False)]),
 ('storm-then-unicast-bridge-rule', [('add', P1, STORM, True), ('add', BR, UNICAST, True)]),
 ('storm-then-router-rule', [('add', P1, STORM, True), ('add', IN, RULE, True)]),
 ('storm-then-egress-rule', [('add', P1, STORM, True), ('add', OUT, RULE, True)]),
 ('bridge-rule-then-storm', [('add', BR, RULE, True), ('add', P1, STORM, False), ('del', BR), ('add', P1, STORM, True)]),
 ('router-rules-then-storm', [('add', IN, RULE, True), ('add', OUT, RULE, True), ('add', P1, STORM, True)]),
 ('sample-then-port-rule', [('add', P1, SAMPLE, True), ('add', P1, RULE, False), ('add', P2, RULE, True)]),
 ('sample-then-bridge-rule', [('add', P1, SAMPLE, True), ('add', BR, RULE, False)]),
 ('sample-then-router-rule', [('add', P1, SAMPLE, True), ('add', IN, RULE, False)]),
 ('sample-then-egress-rule', [('add', P1, SAMPLE, True), ('add', OUT, RULE, False)]),
 ('bridge-rule-then-sample', [('add', BR, RULE, True), ('add', P1, SAMPLE, False), ('del', BR), ('add', P1, SAMPLE, True)]),
 ('router-rule-then-sample', [('add', IN, RULE, True), ('add', P2, SAMPLE, False), ('del', IN), ('add', P2, SAMPLE, True)]),
 ('egress-rule-then-sample', [('add', OUT, RULE, True), ('add', P2, SAMPLE, False), ('del', OUT), ('add', P2, SAMPLE, True)]),
]

def clean():
    sw(' '.join('tc qdisc del dev %s clsact 2>/dev/null;' % d for d in DEVS))

def rows():
    out = sw('cat /sys/kernel/debug/realtek_otto_acl/usage')
    return sum(int(l.split()[1]) for l in out.splitlines()[1:] if l.split())

def run(name, steps):
    bad = []
    clean()
    for n, step in enumerate(steps):
        dev, hook = (step[1].split() + ['ingress'])[:2]
        pref = 10 + n
        if step[0] == 'del':
            sw(f'tc qdisc del dev {dev} clsact')
            continue
        proto, match = step[2]
        sw(f'tc qdisc add dev {dev} clsact 2>/dev/null')
        err = sw(f'tc filter add dev {dev} {hook} pref {pref} protocol {proto} flower {match} 2>&1').strip()
        shown = sw(f'tc filter show dev {dev} {hook} pref {pref}').replace('not_in_hw', '')
        if ('in_hw' in shown) != step[3]:
            bad.append('step %d on %s: in_hw=%s %s' % (n + 1, step[1], 'in_hw' in shown, err.splitlines()[0] if err else ''))
    clean()
    return bad

def main():
    names = sys.argv[1:]
    fail = 0
    if 'act_sample' not in sw('lsmod'):
        print('no act_sample (kmod-sched-act-sample): the sample cases are left out')
    before = rows()
    for name, steps in CASES:
        if names and name not in names:
            continue
        if 'sample' in name and 'act_sample' not in sw('lsmod'):
            continue
        bad = run(name, steps)
        print('%-32s %s' % (name, '; '.join(bad) if bad else 'ok'))
        fail |= bool(bad)
    if rows() != before:
        print('ACL rows in use: %d before, %d now' % (before, rows()))
        fail = 1
    sys.exit(fail)

main()
