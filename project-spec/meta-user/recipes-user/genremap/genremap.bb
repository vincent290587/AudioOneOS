SUMMARY = "Genre map: a map to choose what Spotify plays next"
DESCRIPTION = "Serves the map on port 8099 and plays the routes drawn on it. \
Only the program is here: the map itself (page, towns, covers) holds the \
listener's own artists and is put in ~petalinux/genre-map/site by \
experiments/genre-map/send.sh. Why it works as it does: DESIGN.md there."
PR = "r1"
LICENSE = "MIT"
LIC_FILES_CHKSUM = "file://${COMMON_LICENSE_DIR}/MIT;md5=0835ade698e0bcf8506ecda2f7b4f302"

SRC_URI = "file://route.py \
           file://songs.py \
           file://living.py \
           file://lineups.py \
           file://voyage.py \
           file://shelf.py \
           file://nightly.py \
           file://genremap.init \
          "

S = "${WORKDIR}"

inherit update-rc.d

INITSCRIPT_NAME = "genremap"
# after Spotify's client (soloist 96) and audiolib (97), whose code it uses
INITSCRIPT_PARAMS = "defaults 98 4"

do_install() {
    install -d ${D}${datadir}/genremap ${D}${sysconfdir}/init.d
    install -m 0755 ${S}/route.py ${D}${datadir}/genremap/route.py
    install -m 0644 ${S}/songs.py ${D}${datadir}/genremap/songs.py
    install -m 0644 ${S}/living.py ${D}${datadir}/genremap/living.py
    install -m 0644 ${S}/lineups.py ${D}${datadir}/genremap/lineups.py
    install -m 0644 ${S}/voyage.py ${D}${datadir}/genremap/voyage.py
    install -m 0644 ${S}/shelf.py ${D}${datadir}/genremap/shelf.py
    install -m 0644 ${S}/nightly.py ${D}${datadir}/genremap/nightly.py
    install -m 0755 ${S}/genremap.init ${D}${sysconfdir}/init.d/genremap
}

RDEPENDS:${PN} = "audiolib soloist python3-core python3-json python3-logging \
                  python3-io python3-netclient python3-netserver \
                  python3-threading python3-sqlite3"
