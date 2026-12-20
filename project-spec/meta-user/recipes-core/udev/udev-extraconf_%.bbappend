FILESEXTRAPATHS:prepend := "${THISDIR}/files:"
SRC_URI += "file://audioone-sd"

do_install:append() {
    install -d ${D}${sysconfdir}/udev/mount.ignorelist.d
    install -m 0644 ${WORKDIR}/audioone-sd ${D}${sysconfdir}/udev/mount.ignorelist.d/audioone-sd
}
FILES:${PN} += "${sysconfdir}/udev/mount.ignorelist.d"
