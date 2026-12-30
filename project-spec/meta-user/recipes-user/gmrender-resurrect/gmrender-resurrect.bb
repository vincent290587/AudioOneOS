SUMMARY = "GMediaRenderer Resurrect - DLNA renderer for Linux using GStreamer"
DESCRIPTION = "A DLNA/UPnP audio renderer built on top of GStreamer."
HOMEPAGE = "https://github.com/hzeller/gmrender-resurrect"
PR = "r9"
LICENSE = "GPL-2.0-or-later"
LIC_FILES_CHKSUM = "file://COPYING;md5=4325afd396febcb659c36b49533135d4"

SRC_URI = "git://github.com/hzeller/gmrender-resurrect.git;branch=master;protocol=https \
           file://0001-output_gstreamer-hold-the-audio-device-only-while-playing.patch \
           file://0002-logging-print-tv_usec-as-long.patch \
           file://0003-output_gstreamer-a-new-URI-replaces-a-paused-or-start.patch \
           file://0004-output_gstreamer-announce-CD-pre-emphasis.patch \
           file://60-spdif-out.conf"
SRCREV = "3499c5d1c143aeea65a2e73951330146841dc0e2"

S = "${WORKDIR}/git"

DEPENDS = "gstreamer1.0 gstreamer1.0-plugins-base gstreamer1.0-plugins-good libupnp libtool glib-2.0 alsa-lib"

inherit autotools pkgconfig update-rc.d

# Add debug flags
#DEBUG_BUILD = "1"
#CFLAGS += "-O0 -g3"
#CXXFLAGS += "-O0 -g3"
#EXTRA_OECONF += "--enable-debug"

do_install() {
    oe_runmake install DESTDIR=${D}
    install -d ${D}${sysconfdir}/alsa/conf.d
    install -m 0644 ${WORKDIR}/60-spdif-out.conf ${D}${sysconfdir}/alsa/conf.d/

    # Install SysV init script
    install -d ${D}${sysconfdir}/init.d
    install -m 0755 ${S}/scripts/init.d/gmediarenderer ${D}${sysconfdir}/init.d/gmediarenderer
    # Upstream's script targets a Raspberry Pi install (/usr/local/bin, user
    # pi). Here: our binary, root in the audio group, and the S/PDIF output
    # itself (ALSA PCM spdif_out, 60-spdif-out.conf: S24_LE only; audiohub
    # source "upnp", type direct): no alsaloop in between,
    # so a track's start isn't lost. Patch 0001 makes gmrender hold the
    # device only while it plays and retry while another source has it.
    # The sink is "audioconvert ! alsasink": playbin's volume element (in
    # passthrough at 0 dB) takes no S24_32LE, so without a converter after
    # it the only format both accept is S16, and 24-bit streams would be
    # dithered to 16 bits. Checked exact for 16/44.1 and 24/192.
    # Start at full volume (upstream: -10 dB): volume is set on the
    # amplifier, so the S/PDIF output stays bit-perfect unless an app
    # turns gmrender down.
    sed -i -e 's|^DAEMON_USER=.*|DAEMON_USER="root:audio"|' \
           -e 's|^UPNP_DEVICE_NAME=.*|UPNP_DEVICE_NAME="AudioOne"|' \
           -e 's|^ALSA_DEVICE=.*|ALSA_DEVICE="spdif_out"|' \
           -e 's|\$GS_SINK_PARAM \$GS_DEVICE_PARAM|--gstout-audiopipe="audioconvert dithering=none noise-shaping=none ! alsasink device=$ALSA_DEVICE"|' \
           -e 's|^BINARY_PATH=.*|BINARY_PATH=${bindir}/gmediarender|' \
           -e 's|^INITIAL_VOLUME_DB=.*|INITIAL_VOLUME_DB=0|' \
           ${D}${sysconfdir}/init.d/gmediarenderer
    # Lossy streams (internet radio, MP3/AAC files): prefer FFmpeg's
    # decoders, which output 32-bit float, so the decoded signal reaches the
    # S/PDIF output at 24 bits instead of being rounded to 16 (mpg123 picks
    # S16 first). Lossless decoders (FLAC) keep their native integer format,
    # so those stay bit-perfect. And add "restart", which upstream lacks.
    sed -i -e 's|^export USER HOME$|export USER HOME\nGST_PLUGIN_FEATURE_RANK="avdec_mp3float:MAX,avdec_aac:MAX,mpg123audiodec:NONE"\nexport GST_PLUGIN_FEATURE_RANK|' \
           -e 's|^\tstop)$|\trestart)\n\t\t$0 stop\n\t\tsleep 1\n\t\t$0 start\n\t\t;;\n\n\tstop)|' \
           -e 's|{start\|stop}|{start\|stop\|restart}|' \
           ${D}${sysconfdir}/init.d/gmediarenderer
}

# Register SysV init service
INITSCRIPT_NAME = "gmediarenderer"
INITSCRIPT_PARAMS = "defaults 95 10"

FILES:${PN} += " \
	${sysconfdir}/init.d/gmediarenderer \
	${sysconfdir}/alsa/conf.d/60-spdif-out.conf \
	${datadir}/gmediarender \
"

RDEPENDS:${PN} += "gstreamer1.0 gstreamer1.0-plugins-base gstreamer1.0-plugins-good libupnp \
                   gstreamer1.0-libav"

