include $(TOPDIR)/rules.mk

PKG_NAME:=asic-status
PKG_VERSION:=2
PKG_RELEASE:=1
PKG_LICENSE:=GPL-2.0-only

include $(INCLUDE_DIR)/package.mk

define Package/asic-status
  SECTION:=utils
  CATEGORY:=Utilities
  TITLE:=Realtek Otto switch ASIC status (CLI and LuCI page)
  DEPENDS:=@TARGET_realtek +ucode +ucode-mod-fs
  PKGARCH:=all
endef

define Package/asic-status/description
  Shows the hardware tables of Realtek Otto switches (L3 routes, next
  hops, router MACs, ACL rules, L2 table, VLANs, drop counters) as read from the
  driver's debugfs: "asic-status" on the command line and, when LuCI
  is installed, Status > Switch ASIC.
endef

define Build/Compile
endef

define Package/asic-status/install
	$(INSTALL_DIR) $(1)/usr/sbin
	$(INSTALL_BIN) ./files/usr/sbin/asic-status $(1)/usr/sbin/
	$(INSTALL_DIR) $(1)/www/luci-static/resources/view/status
	$(INSTALL_DATA) ./files/www/luci-static/resources/view/status/asic.js $(1)/www/luci-static/resources/view/status/
	$(INSTALL_DIR) $(1)/usr/share/luci/menu.d
	$(INSTALL_DATA) ./files/usr/share/luci/menu.d/luci-app-asic-status.json $(1)/usr/share/luci/menu.d/
	$(INSTALL_DIR) $(1)/usr/share/rpcd/acl.d
	$(INSTALL_DATA) ./files/usr/share/rpcd/acl.d/luci-app-asic-status.json $(1)/usr/share/rpcd/acl.d/
endef

define Package/asic-status/postinst
#!/bin/sh
[ -n "$${IPKG_INSTROOT}" ] || {
	rm -f /tmp/luci-indexcache.*
	/etc/init.d/rpcd reload 2>/dev/null
}
exit 0
endef

$(eval $(call BuildPackage,asic-status))
