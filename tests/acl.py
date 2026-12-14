#!/usr/bin/env python3
"""ACL offload test: every case adds one flower rule that drops, checks that it is
in hardware and takes the rows expected, and sends UDP probes through the switch
that the rule must drop or must let pass.

The rows tell a rule that fits one template of its blocks from one that takes
a row of each. Needs the test bed of netns.sh, or with --tester a PacketWyrm
tester, whose flows are then the probes. Usage: acl.py [--tester] [case name ...]"""
import sys
from testbed import *

TESTER = '--tester' in sys.argv
OTHER_MAC = '02:00:00:00:00:99'
if TESTER:
    import tester
    # one host behind each port of the tester, with the addresses of the namespaces
    H4 = tester.Host(0, 100, A4['src'], 2), tester.Host(1, 200, A4['dst'], 2)
    H6 = tester.Host(0, 100, A6['src'], 2), tester.Host(1, 200, A6['dst'], 2)
    BACK = [(H4[1], H4[0]), (H6[1], H6[0])]
    MAC = H4[0].mac
else:
    MAC = src_mac()
IN, OUT = VLANDEV[100], VLANDEV[200] + ' egress'

def rows():
    out = sw('cat /sys/kernel/debug/realtek_otto_acl/usage')
    return sum(int(l.split()[1]) for l in out.splitlines()[1:] if l.split())

# name, device and optionally 'egress', protocol, flower match and optionally action, rows it takes (0: not
# offloaded), probes (family, dport, sport, dropped), with 'tcp' after them for a probe that is not UDP: only
# a tester sends those. A case may add rules of other cases first: (name, ...).
CASES = [
 ('v4-smac-sip-dport', PORT, 'ip', f'src_mac {MAC} src_ip {A4["src"]} ip_proto udp dst_port 6001', 2,
  [('4', 6001, None, True), ('4', 6002, None, False), ('6', 6001, None, False)]),
 ('v4-othermac-sip', PORT, 'ip', f'src_mac {OTHER_MAC} src_ip {A4["src"]} ip_proto udp dst_port 6001', 2,
  [('4', 6001, None, False)]),
 ('v4-smac-othersip', PORT, 'ip', f'src_mac {MAC} src_ip 192.168.100.77 ip_proto udp dst_port 6001', 2,
  [('4', 6001, None, False)]),
 ('v4-smac-dip', PORT, 'ip', f'src_mac {MAC} dst_ip {A4["dst"]}', 2,
  [('4', 6001, None, True)]),
 ('v4-smac-only', PORT, 'ip', f'src_mac {MAC}', 1,
  [('4', 6001, None, True), ('6', 6001, None, False)]),
 ('v4-sip-dport', PORT, 'ip', f'src_ip {A4["src"]} ip_proto udp dst_port 6001', 1,
  [('4', 6001, None, True), ('4', 6002, None, False)]),
 ('v6-noaddr-smac-dport', PORT, 'ipv6', f'src_mac {MAC} ip_proto udp dst_port 6001', 2,
  [('6', 6001, None, True), ('6', 6002, None, False), ('4', 6001, None, False)]),
 ('v6-noaddr-othermac-dport', PORT, 'ipv6', f'src_mac {OTHER_MAC} ip_proto udp dst_port 6001', 2,
  [('6', 6001, None, False)]),
 ('v6-dip-dport', PORT, 'ipv6', f'dst_ip {A6["dst"]} ip_proto udp dst_port 6001', 1,
  [('6', 6001, None, True), ('6', 6002, None, False)]),
 ('v6-dip-sport', PORT, 'ipv6', f'dst_ip {A6["dst"]} ip_proto udp src_port 7001', 1,
  [('6', 6001, 7001, True), ('6', 6001, 7002, False)]),
 ('v6-sip-dport', PORT, 'ipv6', f'src_ip {A6["src"]} ip_proto udp dst_port 6001', 1,
  [('6', 6001, None, True), ('6', 6002, None, False)]),
 ('v6-sip-sport', PORT, 'ipv6', f'src_ip {A6["src"]} ip_proto udp src_port 7001', 2,
  [('6', 6001, 7001, True), ('6', 6001, 7002, False)]),
 ('v6-othersip-sport', PORT, 'ipv6', f'src_ip fd88:100::77 ip_proto udp src_port 7001', 2,
  [('6', 6001, 7001, False)]),
 ('v6-sip-dip', PORT, 'ipv6', f'src_ip {A6["src"]} dst_ip {A6["dst"]} ip_proto udp dst_port 6001', 2,
  [('6', 6001, None, True), ('6', 6002, None, False)]),
 ('v6-sip-otherdip', PORT, 'ipv6', f'src_ip {A6["src"]} dst_ip fd88:200::77 ip_proto udp dst_port 6001', 2,
  [('6', 6001, None, False)]),
 ('v6-smac-dip', PORT, 'ipv6', f'src_mac {MAC} dst_ip {A6["dst"]} ip_proto udp dst_port 6001', 2,
  [('6', 6001, None, True), ('6', 6002, None, False)]),
 ('v6-othermac-dip', PORT, 'ipv6', f'src_mac {OTHER_MAC} dst_ip {A6["dst"]} ip_proto udp dst_port 6001', 2,
  [('6', 6001, None, False)]),
 ('v6-mac-low-differs-dip', PORT, 'ipv6', f'src_mac {MAC[:-2]}{int(MAC[-2:], 16) ^ 1:02x} dst_ip {A6["dst"]}', 2,
  [('6', 6001, None, False)]),
 ('v6-mac-high-differs-dip', PORT, 'ipv6', f'src_mac {int(MAC[:2], 16) ^ 2:02x}{MAC[2:]} dst_ip {A6["dst"]}', 2,
  [('6', 6001, None, False)]),
 ('v6-mac-mid-differs-dip', PORT, 'ipv6', f'src_mac {MAC[:6]}{int(MAC[6:8], 16) ^ 1:02x}{MAC[8:]} dst_ip {A6["dst"]}', 2,
  [('6', 6001, None, False)]),
 ('v6-smac-sip', PORT, 'ipv6', f'src_mac {MAC} src_ip {A6["src"]}', 2,
  [('6', 6001, None, True)]),
 ('v6-othermac-sip', PORT, 'ipv6', f'src_mac {OTHER_MAC} src_ip {A6["src"]}', 2,
  [('6', 6001, None, False)]),
 ('v6-smac-sip-dip-ports', PORT, 'ipv6',
  f'src_mac {MAC} src_ip {A6["src"]} dst_ip {A6["dst"]} ip_proto udp src_port 7001 dst_port 6001', 2,
  [('6', 6001, 7001, True), ('6', 6001, 7002, False), ('6', 6002, 7001, False)]),
 ('v6-dmac-dip-rejected', PORT, 'ipv6', f'dst_mac {OTHER_MAC} dst_ip {A6["dst"]}', 0, []),
 ('router-v6-sip-dport', IN, 'ipv6', f'src_ip {A6["src"]} ip_proto udp dst_port 6001', 1,
  [('6', 6001, None, True), ('6', 6002, None, False)]),
 ('router-v6-smac-sip', IN, 'ipv6', f'src_mac {MAC} src_ip {A6["src"]} ip_proto udp dst_port 6001', 2,
  [('6', 6001, None, True), ('6', 6002, None, False)]),
 ('router-v4-smac-sip', IN, 'ip', f'src_mac {MAC} src_ip {A4["src"]} ip_proto udp dst_port 6001', 2,
  [('4', 6001, None, True), ('4', 6002, None, False)]),
 ('router-v4-othermac-sip', IN, 'ip', f'src_mac {OTHER_MAC} src_ip {A4["src"]} ip_proto udp dst_port 6001', 2,
  [('4', 6001, None, False)]),
 # TCP and UDP with the same ports are not the same
 ('v4-tcp-dport', PORT, 'ip', 'ip_proto tcp dst_port 6001', 1,
  [('4', 6001, None, True, 'tcp'), ('4', 6002, None, False, 'tcp'), ('4', 6001, None, False)]),
 ('v4-udp-not-tcp', PORT, 'ip', 'ip_proto udp dst_port 6001', 1,
  [('4', 6001, None, True), ('4', 6001, None, False, 'tcp')]),
 ('v4-tcp-any-port', PORT, 'ip', 'ip_proto tcp', 1,
  [('4', 6001, None, True, 'tcp'), ('4', 6001, None, False), ('6', 6001, None, False, 'tcp')]),
 ('v4-tcp-sip-sport', PORT, 'ip', f'src_ip {A4["src"]} ip_proto tcp src_port 7001', 1,
  [('4', 6001, 7001, True, 'tcp'), ('4', 6001, 7002, False, 'tcp'), ('4', 6001, 7001, False)]),
 ('v6-tcp-dip-dport', PORT, 'ipv6', f'dst_ip {A6["dst"]} ip_proto tcp dst_port 6001', 1,
  [('6', 6001, None, True, 'tcp'), ('6', 6002, None, False, 'tcp'), ('6', 6001, None, False)]),
 ('v6-udp-not-tcp', PORT, 'ipv6', f'dst_ip {A6["dst"]} ip_proto udp dst_port 6001', 1,
  [('6', 6001, None, True), ('6', 6001, None, False, 'tcp')]),
 ('v6-tcp-noaddr-dport', PORT, 'ipv6', 'ip_proto tcp dst_port 6001', 1,
  [('6', 6001, None, True, 'tcp'), ('6', 6001, None, False), ('4', 6001, None, False, 'tcp')]),
 ('router-v4-tcp-sip', IN, 'ip', f'src_ip {A4["src"]} ip_proto tcp dst_port 6001', 1,
  [('4', 6001, None, True, 'tcp'), ('4', 6001, None, False)]),
 ('router-v6-tcp-sip', IN, 'ipv6', f'src_ip {A6["src"]} ip_proto tcp dst_port 6001', 1,
  [('6', 6001, None, True, 'tcp'), ('6', 6001, None, False)]),
 ('egress-v4-tcp-dport', OUT, 'ip', 'ip_proto tcp dst_port 6001', 2,
  [('4', 6001, None, True, 'tcp'), ('4', 6001, None, False), ('4', 6002, None, False, 'tcp')]),
 ('egress-v6-tcp-dport', OUT, 'ipv6', 'ip_proto tcp dst_port 6001', 2,
  [('6', 6001, None, True, 'tcp'), ('6', 6001, None, False)]),
 # Neither the DSCP nor the TCP flags are fields of a rule
 ('v4-tos-rejected', PORT, 'ip', 'ip_tos 0xb8', 0, []),
 ('v6-tos-rejected', PORT, 'ipv6', 'ip_tos 0xb8', 0, []),
 ('v4-tcp-flags-rejected', PORT, 'ip', 'ip_proto tcp tcp_flags 0x02/0x02', 0, []),
 # A pass keeps the rules after it out
 ('v4-pass-then-drop', PORT, 'ip', f'dst_ip {A4["dst"]} ip_proto udp dst_port 6001 action pass', 1,
  [('4', 6001, None, False), ('4', 6002, None, True)], [(PORT, 'ip', 'ip_proto udp')]),
 ('v6-pass-then-drop', PORT, 'ipv6', f'dst_ip {A6["dst"]} ip_proto udp dst_port 6001 action pass', 1,
  [('6', 6001, None, False), ('6', 6002, None, True)], [(PORT, 'ipv6', f'dst_ip {A6["dst"]} ip_proto udp')]),
 # ... also in the blocks before those of its own rules: what has no IPv6 address is matched first
 ('v6-pass-noaddr-drop', PORT, 'ipv6', f'dst_ip {A6["dst"]} ip_proto udp dst_port 6001 action pass', 1,
  [('6', 6001, None, True)], [(PORT, 'ipv6', 'ip_proto udp')]),
 # On egress every rule takes a second row, which keeps out what came in on the VLAN
 ('egress-v4-dport', OUT, 'ip', 'ip_proto udp dst_port 6001', 2,
  [('4', 6001, None, True), ('4', 6002, None, False), ('6', 6001, None, False)]),
 ('egress-v4-sip-dip-ports', OUT, 'ip',
  f'src_ip {A4["src"]} dst_ip {A4["dst"]} ip_proto udp src_port 7001 dst_port 6001', 2,
  [('4', 6001, 7001, True), ('4', 6001, 7002, False), ('4', 6002, 7001, False)]),
 ('egress-v4-othersip', OUT, 'ip', 'src_ip 192.168.100.77 ip_proto udp dst_port 6001', 2,
  [('4', 6001, None, False)]),
 ('egress-v4-smac', OUT, 'ip', f'src_mac {MAC} ip_proto udp dst_port 6001', 2,
  [('4', 6001, None, True), ('4', 6002, None, False)]),
 ('egress-v4-othermac', OUT, 'ip', f'src_mac {OTHER_MAC} ip_proto udp dst_port 6001', 2,
  [('4', 6001, None, False)]),
 ('egress-v6-dport', OUT, 'ipv6', 'ip_proto udp dst_port 6001', 2,
  [('6', 6001, None, True), ('6', 6002, None, False), ('4', 6001, None, False)]),
 ('egress-v6-dip-dport', OUT, 'ipv6', f'dst_ip {A6["dst"]} ip_proto udp dst_port 6001', 2,
  [('6', 6001, None, True), ('6', 6002, None, False)]),
 ('egress-v6-otherdip', OUT, 'ipv6', 'dst_ip fd88:200::77 ip_proto udp dst_port 6001', 2,
  [('6', 6001, None, False)]),
 # What a host in the VLAN sends to the router is forwarded in that VLAN too, and is no egress
 ('egress-keeps-the-router', OUT, 'ip', f'src_ip {A4["dst"]}', 2, ['ping-router']),
 ('egress-of-the-other-vlan', VLANDEV[100] + ' egress', 'ip', 'ip_proto udp dst_port 6001', 2,
  [('4', 6001, None, False)]),
 ('egress-v6-sip-rejected', OUT, 'ipv6', f'src_ip {A6["src"]}', 0, []),
 ('egress-trap-rejected', OUT, 'ip', 'ip_proto udp dst_port 6001 action trap', 0, []),
 ('egress-dmac-rejected', OUT, 'ip', f'dst_mac {OTHER_MAC}', 0, []),
 # A pass on egress keeps the egress rules after it out, and no drop on ingress
 ('egress-pass-then-drop', OUT, 'ip', 'ip_proto udp dst_port 6001 action pass', 2,
  [('4', 6001, None, False), ('4', 6002, None, True)], [(OUT, 'ip', 'ip_proto udp')]),
 ('egress-pass-ingress-drop', OUT, 'ip', 'ip_proto udp dst_port 6001 action pass', 2,
  [('4', 6001, None, True)], [(PORT, 'ip', 'ip_proto udp dst_port 6001')]),
 ('egress-pass-ingress-v6-drop', OUT, 'ipv6', 'ip_proto udp dst_port 6001 action pass', 2,
  [('6', 6001, None, True)], [(PORT, 'ipv6', f'dst_ip {A6["dst"]} ip_proto udp dst_port 6001')]),
 # A drop on egress stands against a pass on ingress
 ('egress-drop-ingress-pass', OUT, 'ip', 'ip_proto udp dst_port 6001', 2,
  [('4', 6001, None, True)], [(PORT, 'ip', f'dst_ip {A4["dst"]} action pass')]),
 ('egress-drop-ingress-v6-pass', OUT, 'ipv6', 'ip_proto udp dst_port 6001', 2,
  [('6', 6001, None, True)], [(PORT, 'ipv6', f'dst_ip {A6["dst"]} action pass')]),
]

def add(dev, proto, match, pref):
    """Adds a rule, to drop unless the match names an action. Returns tc's complaint."""
    dev, hook = (dev.split() + ['ingress'])[:2]
    if 'action' not in match:
        match += ' action drop'
    sw(f'tc qdisc add dev {dev} clsact 2>/dev/null')
    return sw(f'tc filter add dev {dev} {hook} pref {pref} protocol {proto} flower {match} 2>&1').strip()

def in_hw(dev):
    dev, hook = (dev.split() + ['ingress'])[:2]
    return 'in_hw' in sw(f'tc filter show dev {dev} {hook}').replace('not_in_hw', '')

def arrived(probes):
    """The part of each probe (family, destination port, source port, 'tcp' or nothing) that arrives, 0 to 1"""
    if not TESTER:
        return [probe(*p) / 20 for p in probes]
    # The flows back keep the MACs of the hosts in the switch. No rule here is for them.
    pairs = [H6 if p[0] == '6' else H4 for p in probes] + BACK
    ports = [(p[2] or 7000, p[1]) + p[3:] for p in probes] + [(7000, 6999)] * len(BACK)
    stats = tester.run(pairs, seconds=1, port_rate=1e6, frame_len=128, settle=0, ports=ports)
    return [s['rx_frames'] / s['tx_frames'] if s['tx_frames'] else -1 for s in stats[:len(probes)]]

def run(case):
    name, dev, proto, match, want_rows, probes = case[:6]
    others = case[6] if len(case) > 6 else []
    devs = {d.split()[0] for d in [dev] + [o[0] for o in others]}
    bad, note = [], ''
    for d in devs:
        sw(f'tc qdisc del dev {d} clsact 2>/dev/null')
    clean = rows()
    for i, o in enumerate(others):
        add(o[0], o[1], o[2], 20 + i)
    before = rows()
    err = add(dev, proto, match, 10)
    hw = in_hw(dev)
    took = rows() - before
    if hw != bool(want_rows):
        bad.append('in_hw=%s %s' % (hw, err))
    if took != want_rows:
        bad.append('rows=%d, expected %d' % (took, want_rows))
    probes = probes if hw else []
    if 'ping-router' in probes:
        # the router's own address in the VLAN of the rule, from a host in it
        if TESTER:
            note = ' (the router not pinged: the hosts of a tester do not ping)'
        elif '3 received' not in ns(DST_NS, 'ping', '-c', '3', '-W', '1', '-q', '192.168.200.1'):
            bad.append('the router does not answer in its VLAN')
    udp = [p for p in probes if p != 'ping-router']
    if not TESTER and any(len(p) > 4 for p in udp):
        note = ' (%d probes not sent: only a tester sends TCP)' % sum(len(p) > 4 for p in udp)
        udp = [p for p in udp if len(p) == 4]
    for p, got in zip(udp, arrived([p[:3] + p[4:] for p in udp]) if udp else []):
        fam, dport, sport, dropped = p[:4]
        if got != (0 if dropped else 1):
            bad.append('v%s %sdport %d%s: %d%% arrived, expected %s' %
                       (fam, 'tcp ' if len(p) > 4 else '', dport, ' sport %d' % sport if sport else '',
                        round(got * 100), 'none' if dropped else 'all'))
    for d in devs:
        sw(f'tc qdisc del dev {d} clsact')
    if rows() != clean:
        bad.append('rows not released')
    print('%-28s %s' % (name, 'ok' + note if not bad else 'FAIL: ' + '; '.join(bad)), flush=True)
    return not bad

want = [a for a in sys.argv[1:] if a != '--tester']
cases = [c for c in CASES if not want or c[0] in want]
if TESTER:
    tester.need_tester()
    hosts = list(H4 + H6)
    tester.neighbours(hosts, 'del')
    tester.firewall(True)
    try:
        tester.neighbours(hosts)
        # until the ASIC forwards: a rule on egress is not for what the CPU forwards
        both = [H4, H6] + BACK
        if tester.report('no rule', both, tester.run(both, seconds=2, port_rate=1e6, frame_len=128)):
            sys.exit('no traffic through the switch')
        res = [run(c) for c in cases]
    finally:
        tester.pw('test', 'stop')
        tester.neighbours(hosts, 'del')
        tester.firewall(False)
else:
    need_testbed()
    res = [run(c) for c in cases]
print('%d of %d cases passed' % (sum(res), len(res)))
sys.exit(0 if all(res) else 1)
