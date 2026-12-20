SUMMARY = "AirPlay audio player"
DESCRIPTION = "Shairport Sync plays audio streamed from iOS devices, Macs and \
iTunes over AirPlay (classic AirPlay build: no AirPlay 2, no nqptp)."
HOMEPAGE = "https://github.com/mikebrady/shairport-sync"
LICENSE = "MIT & BSD-3-Clause"
LIC_FILES_CHKSUM = "file://LICENSES;md5=3caa3f9f59629dcd65c50738e60b7602"

SRC_URI = "git://github.com/mikebrady/shairport-sync.git;protocol=https;branch=master \
           file://shairport-sync.conf \
           file://shairport-sync.init \
          "
# tag 5.8.2
SRCREV = "28b969a4137090d59c7fc8c18c2e1665d6ef7822"
S = "${WORKDIR}/git"

DEPENDS = "alsa-lib popt libconfig openssl avahi ffmpeg"

inherit autotools pkgconfig update-rc.d useradd

# Classic AirPlay, ALSA output, Avahi for mDNS, metadata (audiohub listens
# for its play/pause events; nowplaying reads the pipe, including the DACP
# details it uses for remote control). FFmpeg decodes ALAC (5.x's default
# decoder; the built-in ones are deprecated). No upstream startup scripts,
# config files or user creation: those hooks run useradd on the build host.
# 5.x splits the metadata outputs: --with-metadata gives the pipe only, the
# UDP feed audiohub listens to (127.0.0.1:5555) needs --with-metadata-multicast.
EXTRA_OECONF = "--with-alsa --with-avahi --with-ssl=openssl --with-metadata \
                --with-metadata-multicast --with-ffmpeg \
                --without-systemv-startup --without-systemd-startup \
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
