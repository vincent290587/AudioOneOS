SUMMARY = "Web page to browse a UPnP media server and play it on AudioOne"
DESCRIPTION = "Lists the music library of one UPnP media server (MiniDLNA) \
and plays tracks through the board's UPnP renderer, showing the track's \
rate next to the S/PDIF output rate."
PR = "r2"
LICENSE = "MIT"
LIC_FILES_CHKSUM = "file://${COMMON_LICENSE_DIR}/MIT;md5=0835ade698e0bcf8506ecda2f7b4f302"

SRC_URI = "file://audiolib \
           file://index.html \
           file://status.html \
           file://audiolib.conf \
           file://audiolib.init \
          "

S = "${WORKDIR}"

inherit update-rc.d

INITSCRIPT_NAME = "audiolib"
# after the UPnP renderer (gmediarenderer 95)
INITSCRIPT_PARAMS = "defaults 97 5"

do_install() {
    install -d ${D}${bindir} ${D}${sysconfdir}/init.d ${D}${datadir}/audiolib
    install -m 0755 ${S}/audiolib ${D}${bindir}/audiolib
    install -m 0644 ${S}/index.html ${D}${datadir}/audiolib/index.html
    install -m 0644 ${S}/status.html ${D}${datadir}/audiolib/status.html
    install -m 0644 ${S}/audiolib.conf ${D}${sysconfdir}/audiolib.conf
    install -m 0755 ${S}/audiolib.init ${D}${sysconfdir}/init.d/audiolib
}

CONFFILES:${PN} = "${sysconfdir}/audiolib.conf"
RDEPENDS:${PN} = "python3-core python3-json python3-logging python3-io \
                  python3-netclient python3-xml python3-html \
                  python3-threading python3-netserver"
