# openwrt-rtl930x-tools

Tools that go with the L3 and ACL hardware offload work on the OpenWrt
`realtek` target (Realtek Otto switches, developed on an RTL9303 XikeStor
SKS8300-8X).

## asic-status

An OpenWrt package that shows the hardware tables of the switch as the
driver reports them in debugfs:

- `asic-status` on the command line: `routes`, `nexthops`, `macs`, `acl`,
  `fdb`, `vlans`, `drops`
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
