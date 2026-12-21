SUMMARY = "Spotify Connect on AudioOne through Spotify Soloist"
DESCRIPTION = "Runs Spotify Soloist (installed by the user on /data: not \
redistributable, and its builds expire after 90 days) with a libpulse \
shim that plays its stream into audiohub's ALSA loopback unchanged \
(no PulseAudio, no resampling, no volume), plus soloist-ctl and \
soloist-wirecheck (bit-perfect check against the S/PDIF monitor)."
LICENSE = "MIT"
LIC_FILES_CHKSUM = "file://${COMMON_LICENSE_DIR}/MIT;md5=0835ade698e0bcf8506ecda2f7b4f302"

SRC_URI = "file://pulse_alsa.c \
           file://soloist.conf \
           file://soloist-run \
           file://soloist-ctl \
           file://soloist-wirecheck \
           file://soloist.init \
          "

S = "${WORKDIR}"

# pulseaudio: its headers only (the shim implements the client API itself)
DEPENDS = "alsa-lib pulseaudio"

inherit update-rc.d

INITSCRIPT_NAME = "soloist"
# after audiohub (94), with the other players
INITSCRIPT_PARAMS = "defaults 96 10"

# Soloist is built with a 64-bit time_t: so is the shim (pa_timing_info)
CFLAGS += "-D_FILE_OFFSET_BITS=64 -D_TIME_BITS=64"

do_compile() {
    ${CC} ${CFLAGS} ${LDFLAGS} -fPIC -shared -fvisibility=hidden \
        -Wall -Wextra -Wno-unused-parameter \
        -Wl,-soname,libpulse.so.0 -Wl,-z,defs \
        -o libpulse.so.0 ${S}/pulse_alsa.c -lasound -lpthread -lm
}

do_install() {
    install -d ${D}${libdir}/soloist ${D}${bindir} ${D}${sysconfdir}/init.d
    install -m 0755 libpulse.so.0 ${D}${libdir}/soloist/libpulse.so.0
    install -m 0755 ${S}/soloist-run ${D}${bindir}/soloist-run
    install -m 0755 ${S}/soloist-ctl ${D}${bindir}/soloist-ctl
    install -m 0755 ${S}/soloist-wirecheck ${D}${bindir}/soloist-wirecheck
    install -m 0644 ${S}/soloist.conf ${D}${sysconfdir}/soloist.conf
    install -m 0755 ${S}/soloist.init ${D}${sysconfdir}/init.d/soloist
}

FILES:${PN} += "${libdir}/soloist"
# the shim is only for Soloist (LD_LIBRARY_PATH): not a libpulse provider
PRIVATE_LIBS = "libpulse.so.0"
CONFFILES:${PN} = "${sysconfdir}/soloist.conf"
RDEPENDS:${PN} = "alsa-lib python3-core python3-json"
