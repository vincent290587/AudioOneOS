SUMMARY = "AirPlay audio player"
DESCRIPTION = "Shairport Sync plays audio streamed from iOS devices, Macs and \
iTunes over AirPlay 2 (with nqptp for the timing) and classic AirPlay."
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

DEPENDS = "alsa-lib popt libconfig openssl avahi ffmpeg \
           libplist libsodium libgcrypt util-linux"

inherit autotools pkgconfig update-rc.d useradd python3native

# AirPlay 2 embeds a binary plist, made at build time with plistutil and
# xxd -i (xml_plist_codegen.sh). Python stand-ins instead of libplist-native
# (swig, python bindings) and vim-native.
ap2_tools() {
    mkdir -p ${WORKDIR}/ap2tools
    cat > ${WORKDIR}/ap2tools/plistutil <<'PY'
#!/usr/bin/env python3
# plistutil -i FILE [-o FILE]: XML plist in, binary plist out (stdout)
import plistlib, sys
a = sys.argv[1:]
src = a[a.index("-i") + 1]
out = open(a[a.index("-o") + 1], "wb") if "-o" in a else sys.stdout.buffer
out.write(plistlib.dumps(plistlib.load(open(src, "rb")), fmt=plistlib.FMT_BINARY))
PY
    cat > ${WORKDIR}/ap2tools/xxd <<'PY'
#!/usr/bin/env python3
# xxd -i: stdin as a C byte list, 12 per line
import sys
d = sys.stdin.buffer.read()
print(",\n".join("  " + ", ".join("0x%02x" % b for b in d[i:i + 12])
                 for i in range(0, len(d), 12)))
PY
    chmod 755 ${WORKDIR}/ap2tools/plistutil ${WORKDIR}/ap2tools/xxd
}
do_configure:prepend() {
    ap2_tools
    export PATH="${WORKDIR}/ap2tools:$PATH"
}
do_compile:prepend() {
    export PATH="${WORKDIR}/ap2tools:$PATH"
}

# AirPlay 2 (classic AirPlay too), ALSA output, Avahi for mDNS, metadata (audiohub listens
# for its play/pause events; nowplaying reads the pipe, including the DACP
# details it uses for remote control). FFmpeg decodes ALAC (5.x's default
# decoder; the built-in ones are deprecated). No upstream startup scripts,
# config files or user creation: those hooks run useradd on the build host.
# 5.x splits the metadata outputs: --with-metadata gives the pipe only, the
# UDP feed audiohub listens to (127.0.0.1:5555) needs --with-metadata-multicast.
EXTRA_OECONF = "--with-airplay-2 --with-alsa --with-avahi --with-ssl=openssl \
                --with-metadata --with-metadata-multicast --with-ffmpeg \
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
RDEPENDS:${PN} = "avahi-daemon nqptp"
