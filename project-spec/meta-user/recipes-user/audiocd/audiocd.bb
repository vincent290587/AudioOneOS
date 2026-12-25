SUMMARY = "Audio CDs from a USB drive"
DESCRIPTION = "cd-paranoia, which reads audio CDs, and access to the drive. \
The kernel's part is recipes-kernel/linux/linux-xlnx/cdrom.cfg."
PR = "r1"
LICENSE = "MIT"
LIC_FILES_CHKSUM = "file://${COMMON_LICENSE_DIR}/MIT;md5=0835ade698e0bcf8506ecda2f7b4f302"

SRC_URI = "file://70-audiocd.rules \
           file://audiocd.ignorelist \
          "

S = "${WORKDIR}"

do_install() {
    install -d ${D}${sysconfdir}/udev/rules.d ${D}${sysconfdir}/udev/mount.ignorelist.d
    install -m 0644 ${S}/70-audiocd.rules ${D}${sysconfdir}/udev/rules.d/
    # an audio CD has no file system: don't try to mount it
    install -m 0644 ${S}/audiocd.ignorelist ${D}${sysconfdir}/udev/mount.ignorelist.d/audiocd
}

# cd-paranoia (the discs), cd-info (what's in the drive)
RDEPENDS:${PN} = "libcdio-paranoia-utils libcdio-utils"
