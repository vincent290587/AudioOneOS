SUMMARY = "Keep single songs from the radio"
DESCRIPTION = "Remembers the last quarter of an hour of the station that plays, \
in memory, and stores a song when the listener presses Keep on audiolib's page. \
Apart from the player and at low priority: docs/radio-keep.md."
PR = "r1"
LICENSE = "MIT"
LIC_FILES_CHKSUM = "file://${COMMON_LICENSE_DIR}/MIT;md5=0835ade698e0bcf8506ecda2f7b4f302"

SRC_URI = "file://radiokeep \
           file://radiokeep.init \
          "

S = "${WORKDIR}"

inherit update-rc.d

INITSCRIPT_NAME = "radiokeep"
# after audiolib (97), which it asks for the station
INITSCRIPT_PARAMS = "defaults 98 4"

do_install() {
    install -d ${D}${bindir} ${D}${sysconfdir}/init.d
    install -m 0755 ${S}/radiokeep ${D}${bindir}/radiokeep
    install -m 0755 ${S}/radiokeep.init ${D}${sysconfdir}/init.d/radiokeep
}

RDEPENDS:${PN} = "audiolib ffmpeg python3-core python3-json python3-logging \
                  python3-io python3-netclient python3-netserver \
                  python3-threading"
