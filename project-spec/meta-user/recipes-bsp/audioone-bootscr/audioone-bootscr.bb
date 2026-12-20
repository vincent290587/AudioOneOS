SUMMARY = "AudioOne boot script for QSPI: A/B slot choice and recovery"
DESCRIPTION = "U-Boot script written to QSPI 0x320000 (docs/ab-update-spec.md). \
Also installed in the rootfs, so a running slot can rewrite QSPI \
(audioone-qspi write --bootscr)."
LICENSE = "MIT"
LIC_FILES_CHKSUM = "file://${COMMON_LICENSE_DIR}/MIT;md5=0835ade698e0bcf8506ecda2f7b4f302"

SRC_URI = "file://boot.cmd"
S = "${WORKDIR}"

DEPENDS = "u-boot-mkimage-native"

inherit deploy

do_compile() {
    mkimage -A arm -T script -C none -n "AudioOne" -d ${S}/boot.cmd ${B}/boot.scr
    # must fit its 64 KB QSPI region
    test $(stat -c %s ${B}/boot.scr) -le 65536
}

do_install() {
    install -d ${D}${datadir}/audioone/qspi
    install -m 0644 ${B}/boot.scr ${D}${datadir}/audioone/qspi/boot.scr
}

do_deploy() {
    install -m 0644 ${B}/boot.scr ${DEPLOYDIR}/audioone-boot.scr
}
addtask deploy after do_compile before do_build

FILES:${PN} = "${datadir}/audioone/qspi"
