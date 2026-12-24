SUMMARY = "Web page to browse a UPnP media server and play it on AudioOne"
DESCRIPTION = "Lists the music library of one UPnP media server (MiniDLNA) \
and plays tracks through the board's UPnP renderer, showing the track's \
rate next to the S/PDIF output rate."
PR = "r4"
# preact.js: htm (Apache-2.0) with Preact (MIT)
LICENSE = "MIT & Apache-2.0"
LIC_FILES_CHKSUM = "file://${COMMON_LICENSE_DIR}/MIT;md5=0835ade698e0bcf8506ecda2f7b4f302 \
                    file://${COMMON_LICENSE_DIR}/Apache-2.0;md5=89aea4e17d99a7cacdbeed46a0096b10"

SRC_URI = "file://audiolib \
           file://index.html \
           file://app.js \
           file://preact.js \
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
    for f in index.html app.js preact.js status.html; do
        install -m 0644 ${S}/$f ${D}${datadir}/audiolib/$f
    done
    install -m 0644 ${S}/audiolib.conf ${D}${sysconfdir}/audiolib.conf
    install -m 0755 ${S}/audiolib.init ${D}${sysconfdir}/init.d/audiolib
}

CONFFILES:${PN} = "${sysconfdir}/audiolib.conf"
RDEPENDS:${PN} = "python3-core python3-json python3-logging python3-io \
                  python3-netclient python3-xml python3-html \
                  python3-threading python3-netserver python3-pillow"
