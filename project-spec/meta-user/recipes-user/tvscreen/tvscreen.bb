SUMMARY = "Now-playing page on the HDMI output, with the TV's remote"
DESCRIPTION = "A large cover, the song and a row of favourites, chosen with \
the TV's remote over HDMI CEC. Uses nowplaying's logic for what plays."
LICENSE = "MIT"
LIC_FILES_CHKSUM = "file://${COMMON_LICENSE_DIR}/MIT;md5=0835ade698e0bcf8506ecda2f7b4f302"

SRC_URI = "file://tvscreen \
           file://hdmi-test \
           file://tvscreen.conf \
           file://tvscreen.init \
          "

S = "${WORKDIR}"

inherit update-rc.d

INITSCRIPT_NAME = "tvscreen"
# after audiolib (97)
INITSCRIPT_PARAMS = "defaults 98 4"

do_install() {
    install -d ${D}${bindir} ${D}${sysconfdir}/init.d
    install -m 0755 ${S}/tvscreen ${S}/hdmi-test ${D}${bindir}/
    install -m 0644 ${S}/tvscreen.conf ${D}${sysconfdir}/tvscreen.conf
    install -m 0755 ${S}/tvscreen.init ${D}${sysconfdir}/init.d/tvscreen
}

CONFFILES:${PN} = "${sysconfdir}/tvscreen.conf"
RDEPENDS:${PN} = "nowplaying python3-mmap"
