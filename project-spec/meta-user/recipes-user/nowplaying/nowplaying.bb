SUMMARY = "Now-playing screen on the ILI9341 SPI TFT (IO cape J6)"
DESCRIPTION = "Shows the source, album art, title, progress and touch \
controls on a 320x240 ILI9341 with XPT2046 touch, from audiolib's status \
and shairport-sync's metadata."
LICENSE = "MIT"
LIC_FILES_CHKSUM = "file://${COMMON_LICENSE_DIR}/MIT;md5=0835ade698e0bcf8506ecda2f7b4f302"

SRC_URI = "file://nowplaying \
           file://nowplaying.conf \
           file://nowplaying.init \
          "

S = "${WORKDIR}"

inherit update-rc.d

INITSCRIPT_NAME = "nowplaying"
# after audiolib (97)
INITSCRIPT_PARAMS = "defaults 98 4"

do_install() {
    install -d ${D}${bindir} ${D}${sysconfdir}/init.d
    install -m 0755 ${S}/nowplaying ${D}${bindir}/nowplaying
    install -m 0644 ${S}/nowplaying.conf ${D}${sysconfdir}/nowplaying.conf
    install -m 0755 ${S}/nowplaying.init ${D}${sysconfdir}/init.d/nowplaying
}

CONFFILES:${PN} = "${sysconfdir}/nowplaying.conf"
RDEPENDS:${PN} = "python3-core python3-json python3-logging python3-io \
                  python3-netclient python3-threading python3-fcntl python3-shell \
                  python3-pillow"
