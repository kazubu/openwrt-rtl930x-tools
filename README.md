# openwrt-rtl930x-tools

Tools that go with the L3 and ACL hardware offload work on the OpenWrt
`realtek` target (Realtek Otto switches, developed on an RTL9303 XikeStor
SKS8300-8X).

## asic-status

An OpenWrt package that shows the hardware tables of the switch as the
driver reports them in debugfs:

- `asic-status` on the command line: `routes`, `nexthops`, `macs`, `acl`,
  `fdb`, `vlans`, `drops`, `scale` for how full each table is, and `failed`
  for the routes that found no room and go through the CPU
- with LuCI installed, a page under Status > Switch ASIC

It needs a kernel with the `rtl_otto` DSA driver that has the debugfs files
it reads (`realtek_otto_l3`, `realtek_otto_acl`, ...); tables the running
driver does not provide are left out.

### Building

Link or copy the package into an OpenWrt tree and select it:

    ln -s /path/to/openwrt-rtl930x-tools/asic-status openwrt/package/asic-status
    make menuconfig        # Utilities -> asic-status
    make package/asic-status/compile

or add this repository as a feed:

    echo 'src-git rtl930x_tools https://github.com/kazubu/openwrt-rtl930x-tools.git' >> feeds.conf
    ./scripts/feeds update rtl930x_tools
    ./scripts/feeds install asic-status

## Firmware builds

`.github/workflows/build.yml` builds OpenWrt images for the XikeStor
SKS8300-8X and SKS8310-8X on GitHub Actions: the tree with the driver work
(`kazubu/openwrt`, branch `rtl930x-acl-l3-host-offload` unless another is
given when the workflow is started by hand), configured from
`config/rtl930x.config`, with `asic-status` built in. The sysupgrade and
initramfs images are attached to the run as an artifact.

Every build on `main` also replaces the files of the
[`latest` release](https://github.com/kazubu/openwrt-rtl930x-tools/releases/tag/latest),
so the newest images are always at the same addresses.

It runs when the package, the configuration or the workflow changes here,
and from the Actions tab ("Run workflow"). A push to the OpenWrt tree cannot
start it, so it also runs every six hours and builds if the branch has moved
since the build in the `latest` release (`sources.txt` there says what that
was built from). GitHub stops scheduled runs in a repository with no activity
for 60 days; a run started by hand brings them back.

## Tests

`tests/` has the tests that run against a real switch: forwarding by the
ASIC, the flower rules and the host table. See `tests/README.md` for the
test bed they need.
