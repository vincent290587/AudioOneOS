SUMMARY = "Audio source selector for the AudioOne audio board"
DESCRIPTION = "Routes the active source (S/PDIF in, H1 and BT I2S, network \
players on ALSA loopback) to the S/PDIF output."
PR = "r1"
LICENSE = "MIT"
LIC_FILES_CHKSUM = "file://${COMMON_LICENSE_DIR}/MIT;md5=0835ade698e0bcf8506ecda2f7b4f302"

SRC_URI = "file://audiohub \
           file://audiohub.conf \
           file://audiohub.init \
          "

S = "${WORKDIR}"

inherit update-rc.d

INITSCRIPT_NAME = "audiohub"
# after networking, before shairport-sync (96)
INITSCRIPT_PARAMS = "defaults 94 10"

do_install() {
    install -d ${D}${bindir} ${D}${sysconfdir}/init.d
    install -m 0755 ${S}/audiohub ${D}${bindir}/audiohub
    install -m 0644 ${S}/audiohub.conf ${D}${sysconfdir}/audiohub.conf
    install -m 0755 ${S}/audiohub.init ${D}${sysconfdir}/init.d/audiohub
}

CONFFILES:${PN} = "${sysconfdir}/audiohub.conf"
RDEPENDS:${PN} = "python3-core python3-json python3-logging python3-io \
                  python3-gpiod alsa-utils-alsaloop alsa-utils-aplay \
                  fpga-manager-script dtc"
