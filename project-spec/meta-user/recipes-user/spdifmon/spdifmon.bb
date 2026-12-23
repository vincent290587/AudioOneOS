SUMMARY = "S/PDIF output monitor and bit-perfect check"
DESCRIPTION = "Reads audio_fpga's spdif_mon block (measured rate, effective \
bit depth, peaks, DoP, a hash of every sample on the wire) and checks UPnP \
tracks against their FLAC/WAV files (pcmhash)."
PR = "r3"
LICENSE = "MIT"
LIC_FILES_CHKSUM = "file://${COMMON_LICENSE_DIR}/MIT;md5=0835ade698e0bcf8506ecda2f7b4f302"

SRC_URI = "file://spdifmon \
           file://spdifmon.init \
           file://pcmhash.c \
          "

S = "${WORKDIR}"

DEPENDS = "flac"

inherit update-rc.d

INITSCRIPT_NAME = "spdifmon"
# after audiohub (94), which loads the PL and its overlay
INITSCRIPT_PARAMS = "defaults 95 5"

do_compile() {
    ${CC} ${CFLAGS} ${LDFLAGS} -Wall -o pcmhash ${S}/pcmhash.c -lFLAC
}

do_install() {
    install -d ${D}${bindir} ${D}${sysconfdir}/init.d
    install -m 0755 ${S}/spdifmon ${D}${bindir}/spdifmon
    install -m 0755 ${B}/pcmhash ${D}${bindir}/pcmhash
    install -m 0755 ${S}/spdifmon.init ${D}${sysconfdir}/init.d/spdifmon
}

RDEPENDS:${PN} = "python3-core python3-json python3-logging python3-io \
                  python3-netclient python3-threading python3-mmap \
                  python3-xml python3-math libflac"
