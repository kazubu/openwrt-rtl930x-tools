# Tests on hardware

These run against a real switch and check what the ASIC does with traffic:
that it forwards between VLANs without the CPU, that flower rules drop what
they should and nothing else, and how the host table copes when it fills up.

## Test bed

One Linux host with two spare ports, each wired to a port of the switch:

```
 host                        switch
 SRC_IF ── VLAN 100 ───────  SW_PORT   ┐ bridge with VLAN filtering,
 DST_IF ── VLAN 200 ───────  any port  ┘ VLAN devices .100 and .200
 (management) ─────────────  any way to reach the switch over SSH
```

On the switch, the bridge's VLAN devices have `192.168.100.1/24`,
`fd88:100::1/64` and `192.168.200.1/24`, `fd88:200::1/64`, and the two ports
carry their VLAN tagged. The host needs `sudo` without a password for
`ip netns`, Python 3, and optionally `sshpass` and `iperf3`.

Copy `env.sh.example` to `env.sh` and fill it in. `netns.sh up` then makes two
network namespaces, `v100` and `v200`, one at each end, with the switch as
their gateway, and puts two firewall rules on the switch (marked `asic-test`)
that let its VLAN devices talk to each other. `netns.sh down` removes all of
it.

The tests add and remove routes and tc rules on the switch. Do not run them
against one that is in use.

## The tests

| Script | What it checks |
|---|---|
| `forward.sh` | Pings both ways, IPv4 and IPv6, and a TCP stream with `iperf3`: nothing but the first packets may go through the CPU. |
| `acl.py` | One flower rule per case, on a port, on a VLAN device (router ACL) or on its egress: the rule is in hardware, takes the rows expected, drops the probes it must and passes the others. Also what the driver has to refuse. `acl.py <case> ...` runs some of them. |
| `hosttable.py` | Adds host routes and counts how many reach the host table, how many fall back to the prefix table and how many entries were moved for them. `--dense 96` crowds 96 buckets of each half to see the table at its limit. |
| `run-all.sh` | Test bed up, all of the above, test bed down. |

`sw.sh <command>` runs a command on the switch, with the settings of
`env.sh`.

## With a tester

More tests need a PacketWyrm tester in place of the host's two ports: its
port 0 where `SRC_IF` was and its port 1 where `DST_IF` was, `PW_PORTS` in `env.sh` naming the two switch ports.
The tester counts every frame, so these see a single lost or doubled frame at
the full rate of the ports, which `iperf3` in a namespace cannot. Its hosts
answer nothing, so the tests give the switch static neighbours for them.

| Script | What it checks |
|---|---|
| `rate.py` | IPv4 and IPv6 both ways between VLAN 100 and VLAN 200 at 9.5 Gbit/s per port: no frame lost, none forwarded by the CPU. The neighbours are there before the switch knows their MACs, so the routes have to turn to forwarding by themselves. |
| `sizes.py` | The flows of `rate.py` with frames of one length after the other: first the shortest there are, 64 bytes on the wire, then those around the powers of two from 78 to 1518 bytes, and then every length mixed. No frame lost. |
| `l2.py` | The same between two hosts in one VLAN, which the switch bridges. Puts a VLAN for it into `/etc/config/network` and takes it out again; if it is stopped half way, the file it started from is `/etc/config/network.pre-l2test`. |
| `acl.py --tester` | The cases of `acl.py`, with flows of the tester for probes: a rule must drop all of a flow or none of it. Only here the probes with TCP are sent, which show that a rule for one of TCP and UDP leaves the other alone. The one case that pings the router only checks its rows. |
| `hosttable.py --tester` | `hosttable.py`, and flows through the first 64 routes while the others are added and while they are removed: no frame lost, none forwarded by the CPU, though entries move to make room. |
| `exclusive.py` | A port that limits its broadcast frames (`police pkts_rate` on the broadcast MAC) or samples its frames (`action sample`) and the ACL rules: the hardware takes no rule that could match a broadcast frame next to the limit, none at all next to the sampler, and the other way round, on the port, on the bridge and on a VLAN device. A rule on a VLAN device stands next to the limit. Needs no traffic; the sample cases need `kmod-sched-act-sample`. |
| `aclfill.py` | Puts 700 drop rules on a port, each with a priority of its own, next to flows at the rate of the ports, one of which a rule drops. Then adds a rule with a priority before all of them: the driver takes every rule out and writes them back in order, and the test counts the frames that pass their rule meanwhile (about 13 ms of the flow). The flows without a rule must lose nothing, the rule must have counted what it dropped, and 1500 more rules than fit must be refused without harm. |
| `churn.py` | Fills the prefix table nearly to its end and sends through routes all over it, while IPv6 routes and then IPv4 routes with a long prefix are added and removed over and over. Each of them moves other routes to another row. No frame may be lost, none forwarded by the CPU, and no /16 matched before a /24 inside it. |
| `exceptions.py` | Next to flows at the rate of the ports, sends frames the ASIC must not route itself: with a TTL or hop limit of 1 or 0, to an address of the switch, and to an address no host has. All of them go to the CPU, far more than it can take. None may arrive, the kernel must answer a TTL of 1 with "time exceeded", the routed flows must lose no frame and the switch must still answer. Frames with a TTL of 2 must all arrive. |
| `flap.py` | Sets a port of the switch down and up again under flows at the rate of the ports, each port in turn, for 2 seconds and for 20. The switch drops what it learned on the port. Five seconds after the link is back no frame may be lost, none forwarded by the CPU, and every route must forward. |
| `moves.py` | A host in VLAN 200 comes back with another MAC while flows run at the rate of the ports, and then moves to the other port of the tester. The routes must go through the L2 entry of the new MAC and follow the host to its new port: no frame lost afterwards, none forwarded by the CPU. |
| `alone.py` | Takes the second port of the tester out of the bridge and gives it VLAN 200 as a VLAN device of its own. Nothing learns a MAC on such a port, so the driver writes the L2 entry of the next hop itself: the test sends both ways at the rate of the ports, no frame lost, and checks that the entry is static. Then the port goes back into the bridge and the same flows must pass, through an entry the switch learned. |
| `vlans.py` | Adds 100 VLANs to the switch and sends from each to the next: no frame lost. Then gives three VLAN devices a MAC of their own, sends again, and puts the MACs back. Checks that devices with the same MAC share a source MAC entry and that the tables are as before once the VLANs are gone. `--vlans 130` shows what happens past the 128 egress interfaces and the 511 prefix rows. |

A frame of 64 bytes has no room for the sequence number and the time that the
tester puts into the others, so for these it only counts: as many must arrive
as were sent. It tells such flows apart by addresses, ports and VLAN, and a
routed frame arrives in another VLAN, so `tester.py` has the tester leave the
VLAN out for the flows the switch routes (`match: { vlan: 0 }`).

`run-all.sh --tester` runs all of these, about half an hour.

`vlans.py` appends to `/etc/config/network` of the switch and reloads the
network, and puts the file back at the end. If it is stopped half way, the
file it started from is `/etc/config/network.pre-vlantest`.
`alone.py` and `moves.py` change the same file and put it back; their copies
are `/etc/config/network.pre-alonetest` and `.pre-movetest`.
