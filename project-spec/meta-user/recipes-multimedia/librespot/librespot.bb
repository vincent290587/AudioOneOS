SUMMARY = "Spotify Connect receiver"
DESCRIPTION = "librespot, prebuilt by tools/build-librespot.sh: PetaLinux \
2025.1's Rust (1.75) is too old for it. Plays into ALSA loopback \
subdevice 2, which audiohub routes to the S/PDIF output as 'spotify'."
HOMEPAGE = "https://github.com/librespot-org/librespot"
LICENSE = "MIT"
LIC_FILES_CHKSUM = "file://${COMMON_LICENSE_DIR}/MIT;md5=0835ade698e0bcf8506ecda2f7b4f302"

# files/librespot is not in git: run tools/build-librespot.sh first
SRC_URI = "file://librespot \
           file://librespot.init \
           file://librespot.default \
          "
S = "${WORKDIR}"

inherit update-rc.d useradd

USERADD_PACKAGES = "${PN}"
USERADD_PARAM:${PN} = "-r -M -N -g audio -d /var/lib/librespot -s /bin/false librespot"

do_install() {
    install -D -m 0755 ${WORKDIR}/librespot ${D}${bindir}/librespot
    install -D -m 0755 ${WORKDIR}/librespot.init ${D}${sysconfdir}/init.d/librespot
    install -D -m 0644 ${WORKDIR}/librespot.default ${D}${sysconfdir}/default/librespot
    # credential cache: the account stays signed in across reboots
    install -d -m 0750 ${D}/var/lib/librespot
    chown librespot:audio ${D}/var/lib/librespot
}

INITSCRIPT_NAME = "librespot"
INITSCRIPT_PARAMS = "defaults 96 10"

FILES:${PN} += "/var/lib/librespot"
CONFFILES:${PN} = "${sysconfdir}/default/librespot"
# links libasound: DEPENDS lets the shlib scan map it to alsa-lib
DEPENDS = "alsa-lib"
RDEPENDS:${PN} = "avahi-daemon"

# prebuilt and stripped by the build script
INHIBIT_PACKAGE_STRIP = "1"
INHIBIT_PACKAGE_DEBUG_SPLIT = "1"
INSANE_SKIP:${PN} += "already-stripped ldflags"
