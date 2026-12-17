SUMMARY = "AirPlay audio player"
DESCRIPTION = "Shairport Sync plays audio streamed from iOS devices, Macs and \
iTunes over AirPlay (classic AirPlay 1 build)."
HOMEPAGE = "https://github.com/mikebrady/shairport-sync"
LICENSE = "MIT & BSD-3-Clause"
LIC_FILES_CHKSUM = "file://LICENSES;md5=9f329b7b34fcd334fb1f8e2eb03d33ff"

SRC_URI = "git://github.com/mikebrady/shairport-sync.git;protocol=https;branch=master \
           file://shairport-sync.conf \
           file://shairport-sync.init \
          "
# tag 4.3.7
SRCREV = "0b1c4391ffd398e7b145eb4b98416261380adeea"
S = "${WORKDIR}/git"

DEPENDS = "alsa-lib popt libconfig openssl avahi"

inherit autotools pkgconfig update-rc.d useradd

# AirPlay 1, ALSA output, Avahi for mDNS, metadata (audiohub listens for
# its play/pause events). No upstream startup scripts,
# config files or user creation: those hooks run useradd on the build host.
EXTRA_OECONF = "--with-alsa --with-avahi --with-ssl=openssl --with-metadata \
                --without-systemv --without-systemd \
                --without-configfiles --without-create-user-group"

USERADD_PACKAGES = "${PN}"
USERADD_PARAM:${PN} = "-r -M -N -g audio -d /nonexistent -s /bin/false shairport-sync"

do_install:append() {
    install -d ${D}${sysconfdir}/init.d
    install -m 0644 ${WORKDIR}/shairport-sync.conf ${D}${sysconfdir}/shairport-sync.conf
    install -m 0755 ${WORKDIR}/shairport-sync.init ${D}${sysconfdir}/init.d/shairport-sync
}

INITSCRIPT_NAME = "shairport-sync"
INITSCRIPT_PARAMS = "defaults 96 10"

CONFFILES:${PN} = "${sysconfdir}/shairport-sync.conf"
RDEPENDS:${PN} = "avahi-daemon"
