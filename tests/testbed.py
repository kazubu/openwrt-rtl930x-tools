"""What the Python tests share: the settings of env.sh, commands on the switch
and in the two namespaces, and UDP probes through the switch."""
import os, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))

def _settings():
    out = subprocess.run(['bash', '-c', '. "%s/lib.sh" && env -0' % HERE], capture_output=True, text=True)
    if out.returncode:
        sys.exit(out.stderr.strip() or 'cannot read the settings')
    return dict(l.split('=', 1) for l in out.stdout.split('\0') if '=' in l)

ENV = _settings()
SRC_NS, DST_NS = 'v100', 'v200'
SRC_DEV = ENV['SRC_IF'] + '.100'
PORT = ENV['SW_PORT']
VLANDEV = {100: ENV['SW_BRIDGE'] + '.100', 200: ENV['SW_BRIDGE'] + '.200'}
A4 = {'src': '192.168.100.2', 'dst': '192.168.200.2'}
A6 = {'src': 'fd88:100::2', 'dst': 'fd88:200::2'}

def sw(cmd, stdin=None):
    """Output of a command on the switch"""
    return subprocess.run([HERE + '/sw.sh', cmd], capture_output=True, text=True, input=stdin).stdout

def ns(name, *cmd, bg=False):
    argv = ['sudo', '-n', 'ip', 'netns', 'exec', name] + list(cmd)
    if bg:
        return subprocess.Popen(argv, stdout=subprocess.PIPE, text=True)
    return subprocess.run(argv, capture_output=True, text=True).stdout

def probe(fam, dport, sport=None):
    """Datagrams out of 20, sent from v100 to v200, that arrive"""
    rx = ns(DST_NS, 'python3', '-I', HERE + '/udp.py', 'recv', fam, str(dport), bg=True)
    dst = (A6 if fam == '6' else A4)['dst']
    ns(SRC_NS, 'python3', '-I', HERE + '/udp.py', 'send', fam, dst, str(dport), *([str(sport)] if sport else []))
    return int(rx.communicate()[0].strip() or 0)

def src_mac():
    return ns(SRC_NS, 'cat', '/sys/class/net/%s/address' % SRC_DEV).strip()

def need_testbed():
    if probe('4', 6001) != 20 or probe('6', 6001) != 20:
        sys.exit('no traffic through the switch: run netns.sh up first')
