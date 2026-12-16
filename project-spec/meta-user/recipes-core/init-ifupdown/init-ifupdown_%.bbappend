# Install AudioOne's /etc/network/interfaces: the en* port runs "udhcpc -b"
# (keeps retrying) instead of ifupdown's "udhcpc -n" (gives up after ~9 s,
# often before the gigabit link is up at boot).
#
# project-spec/configs/init-ifupdown/interfaces can't carry this: petalinux-build
# regenerates that file on every build. The file has its own name so the
# search order of FILESEXTRAPATHS doesn't matter.
FILESEXTRAPATHS:prepend := "${THISDIR}/files:"
SRC_URI += "file://interfaces-audioone"

do_install:append () {
	install -m 0644 ${WORKDIR}/interfaces-audioone ${D}${sysconfdir}/network/interfaces
}
