SUMMARY = "Keep single songs from the radio"
DESCRIPTION = "Remembers the last quarter of an hour of the station that plays, \
in memory, and stores a song when the listener presses Keep on audiolib's page. \
Apart from the player and at low priority: docs/radio-keep.md."
PR = "r2"
LICENSE = "MIT"
LIC_FILES_CHKSUM = "file://${COMMON_LICENSE_DIR}/MIT;md5=0835ade698e0bcf8506ecda2f7b4f302"

SRC_URI = "file://radiokeep \
           file://radiokeep.init \
           file://radiokeep-ftp \
           file://radiokeep-ftp.conf \
           file://radiokeep-ftp.init \
          "

S = "${WORKDIR}"

inherit update-rc.d

# radiokeep-ftp: the kept songs over FTP, read only
PACKAGES =+ "${PN}-ftp"
INITSCRIPT_PACKAGES = "${PN} ${PN}-ftp"
INITSCRIPT_NAME:${PN} = "radiokeep"
INITSCRIPT_NAME:${PN}-ftp = "radiokeep-ftp"
INITSCRIPT_PARAMS:${PN}-ftp = "defaults 99 4"
# after audiolib (97), which it asks for the station
INITSCRIPT_PARAMS:${PN} = "defaults 98 4"

do_install() {
    install -d ${D}${bindir} ${D}${sysconfdir}/init.d
    install -m 0755 ${S}/radiokeep ${D}${bindir}/radiokeep
    install -m 0755 ${S}/radiokeep.init ${D}${sysconfdir}/init.d/radiokeep
    install -d ${D}${libexecdir}
    install -m 0755 ${S}/radiokeep-ftp ${D}${libexecdir}/radiokeep-ftp
    install -m 0644 ${S}/radiokeep-ftp.conf ${D}${sysconfdir}/radiokeep-ftp.conf
    install -m 0755 ${S}/radiokeep-ftp.init ${D}${sysconfdir}/init.d/radiokeep-ftp
}

FILES:${PN}-ftp = "${libexecdir}/radiokeep-ftp ${sysconfdir}/radiokeep-ftp.conf \
                   ${sysconfdir}/init.d/radiokeep-ftp"
RDEPENDS:${PN}-ftp = "busybox util-linux-setpriv util-linux-ionice"

RDEPENDS:${PN} = "${PN}-ftp audiolib ffmpeg python3-core python3-json python3-logging \
                  python3-io python3-netclient python3-netserver \
                  python3-threading"
