SUMMARY = "Bit-perfect test files and player"
DESCRIPTION = "Installs the amplifier's bit-perfect verification WAV files \
and mdac-play, which plays them unaltered on the S/PDIF output."
LICENSE = "CLOSED"

SRC_URI = " \
    file://16_192k_PerfectTest.wav \
    file://16_44k_PerfectTest.wav \
    file://16_48k_PerfectTest.wav \
    file://24_192k_PerfectTest.wav \
    file://24_48k_PerfectTest.wav \
    file://24_96k_PerfectTest.wav \
    file://mdac-play \
"

S = "${WORKDIR}"

do_install() {
    install -d ${D}${datadir}/sounds/mdac ${D}${bindir}
    install -m 0644 ${WORKDIR}/*.wav ${D}${datadir}/sounds/mdac/
    install -m 0755 ${WORKDIR}/mdac-play ${D}${bindir}/mdac-play
}

FILES:${PN} += "${datadir}/sounds/mdac"
RDEPENDS:${PN} = "python3-core python3-crypt python3-io alsa-utils-aplay"
