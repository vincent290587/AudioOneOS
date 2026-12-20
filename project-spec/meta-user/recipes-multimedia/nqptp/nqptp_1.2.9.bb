SUMMARY = "Not Quite PTP: the timing companion of shairport-sync's AirPlay 2"
DESCRIPTION = "Monitors the PTP timing of AirPlay 2 senders and shares it with \
shairport-sync through shared memory. Runs as root (UDP ports 319 and 320)."
HOMEPAGE = "https://github.com/mikebrady/nqptp"
LICENSE = "GPL-2.0-only"
LIC_FILES_CHKSUM = "file://LICENSE;md5=b234ee4d69f5fce4486a80fdaf4a4263"

SRC_URI = "git://github.com/mikebrady/nqptp.git;protocol=https;branch=main \
           file://nqptp.init \
          "
# tag 1.2.9
SRCREV = "ab8fb67483411640fd7f1e193889482f2421c37c"
S = "${WORKDIR}/git"

inherit autotools update-rc.d

do_install:append() {
    install -d ${D}${sysconfdir}/init.d
    install -m 0755 ${WORKDIR}/nqptp.init ${D}${sysconfdir}/init.d/nqptp
}

INITSCRIPT_NAME = "nqptp"
# before shairport-sync (96)
INITSCRIPT_PARAMS = "defaults 95 11"
