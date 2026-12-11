#!/usr/bin/env python3
"""UDP probe: 'udp.py recv <4|6> <port>' counts datagrams for 3 s,
'udp.py send <4|6> <address> <port> [source port]' sends 20."""
import socket, sys, time

mode, fam = sys.argv[1], socket.AF_INET6 if sys.argv[2] == '6' else socket.AF_INET
s = socket.socket(fam, socket.SOCK_DGRAM)
if mode == 'recv':
    s.bind(('::' if fam == socket.AF_INET6 else '0.0.0.0', int(sys.argv[3])))
    s.settimeout(3)
    n = 0
    try:
        while True:
            s.recv(100)
            n += 1
    except socket.timeout:
        pass
    print(n)
else:
    if len(sys.argv) > 5:
        s.bind(('::' if fam == socket.AF_INET6 else '0.0.0.0', int(sys.argv[5])))
    time.sleep(0.7)
    for i in range(20):
        s.sendto(b'x', (sys.argv[3], int(sys.argv[4])))
        time.sleep(0.02)
