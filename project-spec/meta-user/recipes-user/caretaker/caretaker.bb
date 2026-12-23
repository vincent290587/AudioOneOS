SUMMARY = "Restarts what fails, and keeps a logbook over reboots"
DESCRIPTION = "Checks every 30 s that each AudioOne service answers, restarts \
it if not, reboots the box when that doesn't help, and writes what happened \
to /data/log/caretaker for a checkup weeks later (tools/checkup.sh)."
LICENSE = "MIT"
LIC_FILES_CHKSUM = "file://${COMMON_LICENSE_DIR}/MIT;md5=0835ade698e0bcf8506ecda2f7b4f302"

SRC_URI = "file://caretaker"
S = "${WORKDIR}"

# started by init itself (sysvinit-inittab_%.bbappend), which starts it again
# if it ever ends: nothing else looks after the caretaker
do_install() {
    install -d ${D}${bindir}
    install -m 0755 ${S}/caretaker ${D}${bindir}/caretaker
}

RDEPENDS:${PN} = "python3-core python3-io python3-json python3-logging \
                  python3-netclient python3-threading python3-compression \
                  u-boot-fw-utils"
