"""What the tests with a PacketWyrm tester share: hosts behind its two ports,
flows between them, and what the switch needs to route for hosts that never
answer a neighbour request."""
import ipaddress, json, os, subprocess, sys, tempfile, time
from testbed import ENV, sw

PKTWYRM = (ENV.get('PKTWYRM') or 'pktwyrm').split()
PORTS = (ENV.get('PW_PORTS') or '').split()
BRIDGE = ENV['SW_BRIDGE']
MAX_FLOWS = 128
USAGE = '/sys/kernel/debug/realtek_otto_l3/usage'
ROUTES = '/sys/kernel/debug/realtek_otto_l3/routes'
SETTLE_RATE = 20e6	# bit/s per port: what the CPU forwards with time to spare

def pw(*args):
    out = subprocess.run(PKTWYRM + list(args), capture_output=True, text=True)
    if out.returncode and args[:2] != ('test', 'run'):
        sys.exit('pktwyrm %s: %s' % (' '.join(args), (out.stderr or out.stdout).strip()))
    return out.stdout

def need_tester():
    if len(PORTS) != 2:
        sys.exit('set PW_PORTS in env.sh to the two switch ports the tester is wired to')
    pw('rpc', 'version')

def host_mac(port, n):
    """MAC of host n behind a port of the tester"""
    return '02:a5:02:%02x:%02x:%02x' % (port + 1, n >> 8, n & 255)

def switch_mac(vlan=None):
    return sw('cat /sys/class/net/%s/address' % (BRIDGE if vlan is None else '%s.%d' % (BRIDGE, vlan))).strip()

class Host:
    """A host in a VLAN behind a port of the tester. The switch gets a static
    neighbour for it, as nothing answers for the address."""
    def __init__(self, port, vlan, addr, n):
        self.port, self.vlan, self.addr, self.mac = port, vlan, addr, host_mac(port, n)
        self.dev = '%s.%d' % (BRIDGE, vlan)

    def neigh(self, op='replace'):
        fam = '-6 ' if ':' in self.addr else ''
        if op == 'del':
            return 'ip %sneigh del %s dev %s' % (fam, self.addr, self.dev)
        return 'ip %sneigh replace %s lladdr %s dev %s nud permanent' % (fam, self.addr, self.mac, self.dev)

def neighbours(hosts, op='replace'):
    sw('sh -s', stdin='\n'.join(h.neigh(op) for h in hosts) + '\n')

FW_UP = ('nft insert rule inet fw4 forward iifname "%s.*" oifname "%s.*" counter accept comment \\"asic-test\\"'
         % (BRIDGE, BRIDGE))
FW_DOWN = '''nft -a list chain inet fw4 forward 2>/dev/null | grep asic-test | while read -r l; do
	nft delete rule inet fw4 forward handle ${l##*handle }
done'''

def firewall(up):
    """The rule that lets the VLAN devices of the switch talk to each other.
    It also counts what the CPU forwarded."""
    sw(FW_DOWN)
    if up:
        sw(FW_UP)

def cpu_forwarded():
    out = sw('nft list chain inet fw4 forward | grep asic-test')
    return int(out.split('packets ')[1].split()[0]) if 'packets ' in out else 0

def usage():
    """The usage file of the driver: {resource: (used, size)}, size None where it has none"""
    rows = [l.split() for l in sw('cat ' + USAGE).splitlines()[1:]]
    return {r[0]: (int(r[1]), None if r[2] == '-' else int(r[2])) for r in rows if len(r) == 3}

def flow_yaml(fid, src, dst, dmac, rate, frame_len, sport=None, dport=None, l4='udp', raw=False):
    v6 = ':' in src.addr
    ip = ('ipv6: { src: "%s", dst: "%s", hop_limit: 64 }' if v6 else 'ipv4: { src: "%s", dst: "%s", ttl: 64 }')
    length = ('frame_len: %d' % frame_len if isinstance(frame_len, int) else
              'frame_len_min: %d, frame_len_max: %d, frame_len_step: %d' % frame_len)
    # A frame with the tester's own header has a sequence number and a time in it, and is
    # no shorter than 78 bytes. One without is counted by its addresses and ports, no more.
    if raw:
        measure = ('    classify: header\n'
                   '    traffic: { %s, rate_bps: %d, payload: "increment", frame_template: raw }\n')
    else:
        measure = ('    traffic: { %s, rate_bps: %d, payload: "increment", insert_sequence: true, insert_timestamp: true }\n'
                   '    measurements: { loss: true, latency: true, jitter: true }\n')
    return """  - id: %d
    name: "%s-%d-to-%d-p%d"
    tx_global_port: %d
    rx_global_port: %d
    l2:   { src_mac: "%s", dst_mac: "%s", vlan: %d }
    %s
    %s:  { src_port: %d, dst_port: %d }
%s""" % (fid, 'v6' if v6 else 'v4', src.vlan, dst.vlan, src.port, src.port, dst.port, src.mac, dmac, src.vlan,
         ip % (src.addr, dst.addr), l4, sport or 49152, dport or 20000 + fid, measure % (length, rate))

def forwarding(hosts):
    """Whether the ASIC forwards to each of the hosts: its route says so"""
    fwd = set()
    for l in sw('cat ' + ROUTES).splitlines():
        f = l.split()
        if len(f) > 10 and f[10] == 'fwd':
            fwd.add(ipaddress.ip_address(f[9].split('/')[0]))
    return all(ipaddress.ip_address(h.addr) in fwd for h in hosts)

class Counter:
    """What stands in for the source of a raw flow that the switch routes, see load()"""
    mac = '02:a5:02:fe:00:01'
    def __init__(self, src, dst):
        self.port, self.vlan, self.addr = dst.port, dst.vlan, src.addr

def routed(pairs, raw):
    """The pairs, by their place, whose raw flows need another flow to count them"""
    return [i for i, (s, d) in enumerate(pairs) if raw and s.vlan != d.vlan]

def load(pairs, port_rate, frame_len, dmac, ports=None, raw=False):
    bridge_mac = switch_mac()
    per_port = [sum(1 for s, _ in pairs if s.port == p) for p in (0, 1)]
    text = 'flows:\n' + ''.join(
        flow_yaml(i + 1, s, d, dmac(s) if dmac else bridge_mac, int(port_rate / per_port[s.port]), frame_len,
                  *(ports[i] if ports else ()), raw=raw)
        for i, (s, d) in enumerate(pairs))
    # The tester tells raw flows apart by their addresses, their ports and their VLAN, and a
    # frame that was routed has another VLAN. A second flow with the VLAN it arrives in counts
    # it. That flow sends too, as every flow does: a frame a second, to a MAC nobody has, out
    # of the port it would arrive on, so none of its own comes back.
    shortest = frame_len if isinstance(frame_len, int) else frame_len[0]
    for n, i in enumerate(routed(pairs, raw)):
        s, d = pairs[i]
        sport, dport = (ports[i] if ports else (None, None))[:2]
        text += flow_yaml(len(pairs) + n + 1, Counter(s, d), d, '02:a5:02:fe:00:02', shortest * 8, frame_len,
                          sport, dport or 20000 + i + 1, *(ports[i][2:] if ports else ()), raw=True)
    with tempfile.NamedTemporaryFile('w', suffix='.yaml', delete=False) as f:
        f.write(text)
    try:
        pw('load', f.name)
    finally:
        os.unlink(f.name)

def run(pairs, seconds=10, port_rate=1e9, frame_len=256, settle=90, dmac=None, ports=None, raw=False):
    """Send the flows of pairs, a list of (source host, destination host), and
    return what the tester counted for each, in that order.

    port_rate is shared by the flows of a port. Before the counted run the
    flows run slowly, for up to settle seconds: the switch learns the hosts'
    MACs from them, and the driver then turns to forwarding within its next
    check. They are slow because the CPU forwards them until then, and has no
    time for that check when it gets all a port can send. dmac(source host)
    names the router MAC a host sends to, the MAC of the bridge otherwise.
    frame_len is a length, or (first, last, step) for frames of every length
    from first to last in turn. raw flows have frames without the tester's
    header, which may be shorter: all they tell is how many arrived, and lost is
    then how many did not.
    ports gives the (source port, destination port) of each flow, None for
    the one a flow has otherwise, and 'tcp' after them for a flow that is not UDP."""
    if len(pairs) + len(routed(pairs, raw)) > MAX_FLOWS:
        sys.exit('%d flows, the tester has %d' % (len(pairs) + len(routed(pairs, raw)), MAX_FLOWS))
    if settle:
        load(pairs, min(port_rate, SETTLE_RATE), frame_len, dmac, ports, raw)
        pw('test', 'start')
        end = time.time() + settle
        while time.time() < end and not forwarding([d for _, d in pairs]):
            time.sleep(3)
        pw('test', 'stop')
    load(pairs, port_rate, frame_len, dmac, ports, raw)
    pw('test', 'run', '--duration', '%ds' % seconds)
    flows = {x['id']: x for x in json.loads(pw('flow', 'stats', '--json'))['flows']}
    stats = [flows[i + 1] for i in range(len(pairs))]
    for n, i in enumerate(routed(pairs, raw)):
        stats[i]['rx_frames'] = flows[len(pairs) + n + 1]['rx_frames']
    if raw:
        for s in stats:
            s['lost'] = s['tx_frames'] - s['rx_frames']
    return stats

def passed(stat):
    """All of a flow arrived, once. A flow the CPU forwards loses most of its frames."""
    return stat['rx_frames'] > 0 and stat['lost'] == 0 and stat['duplicate'] == 0

def report(what, pairs, stats, quiet=False):
    """Print the verdict of a run and return the pairs that failed"""
    bad = [(p, s) for p, s in zip(pairs, stats) if not passed(s)]
    tx = sum(s['tx_frames'] for s in stats)
    lat = [s['avg_latency'] for s in stats if s['rx_frames'] and s.get('avg_latency')]
    print('%s: %s (%d flows, %d frames, %d lost, %d duplicate%s)' % (
        what, 'FAIL' if bad else 'ok', len(stats), tx, sum(s['lost'] for s in stats),
        sum(s['duplicate'] for s in stats),
        ', latency %d..%d ticks' % (min(lat), max(lat)) if lat else ''))
    if not quiet:
        for (s, d), st in bad[:8]:
            print('  %s -> %s: %d sent, %d received, %d lost' % (s.addr, d.addr, st['tx_frames'], st['rx_frames'], st['lost']))
        if len(bad) > 8:
            print('  and %d more' % (len(bad) - 8))
    return [p for p, _ in bad]
