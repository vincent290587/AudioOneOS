SUMMARY = "Audio CDs from a USB drive"
DESCRIPTION = "Reads the disc with cd-paranoia ahead of the player and \
serves it to gmrender as one stream; audiolib shows and plays it. \
The kernel's part is recipes-kernel/linux/linux-xlnx/cdrom.cfg."
PR = "r2"
LICENSE = "MIT"
LIC_FILES_CHKSUM = "file://${COMMON_LICENSE_DIR}/MIT;md5=0835ade698e0bcf8506ecda2f7b4f302"

SRC_URI = "file://audiocd \
           file://audiocd.conf \
           file://audiocd.init \
           file://70-audiocd.rules \
           file://audiocd.ignorelist \
          "

S = "${WORKDIR}"

inherit update-rc.d

INITSCRIPT_NAME = "audiocd"
# before audiolib (97)
INITSCRIPT_PARAMS = "defaults 96 6"

do_install() {
    install -d ${D}${bindir} ${D}${sysconfdir}/init.d
    install -m 0755 ${S}/audiocd ${D}${bindir}/audiocd
    install -m 0644 ${S}/audiocd.conf ${D}${sysconfdir}/audiocd.conf
    install -m 0755 ${S}/audiocd.init ${D}${sysconfdir}/init.d/audiocd
    install -d ${D}${sysconfdir}/udev/rules.d ${D}${sysconfdir}/udev/mount.ignorelist.d
    install -m 0644 ${S}/70-audiocd.rules ${D}${sysconfdir}/udev/rules.d/
    # an audio CD has no file system: don't try to mount it
    install -m 0644 ${S}/audiocd.ignorelist ${D}${sysconfdir}/udev/mount.ignorelist.d/audiocd
}

CONFFILES:${PN} = "${sysconfdir}/audiocd.conf"
# cd-paranoia (the discs), cd-info (what's in the drive)
RDEPENDS:${PN} = "libcdio-paranoia-utils libcdio-utils \
                  python3-core python3-fcntl python3-json python3-logging \
                  python3-io python3-netclient python3-netserver python3-threading"
