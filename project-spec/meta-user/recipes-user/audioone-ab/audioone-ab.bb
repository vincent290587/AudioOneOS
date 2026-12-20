SUMMARY = "AudioOne A/B updates: persistent /data, mark-good check, QSPI tool"
DESCRIPTION = "docs/ab-update-spec.md. audioone-data mounts /data and binds \
the persistent state over the read-only root; audioone-mark-good marks the \
booted slot good once the audio system works; audioone-qspi writes the boot \
firmware, boot script and recovery image to QSPI; audioone-dev switches a \
slot to read-write for experiments."
LICENSE = "MIT"
LIC_FILES_CHKSUM = "file://${COMMON_LICENSE_DIR}/MIT;md5=0835ade698e0bcf8506ecda2f7b4f302"

SRC_URI = " \
    file://audioone-data.init \
    file://audioone-mark-good.init \
    file://audioone-qspi \
    file://audioone-dev \
    file://fw_env.config \
    file://sudoers-bringup \
"
S = "${WORKDIR}"

inherit update-rc.d

INITSCRIPT_PACKAGES = "${PN}"
INITSCRIPT_NAME:${PN} = "audioone-data"
INITSCRIPT_PARAMS:${PN} = "start 30 S ."

do_install() {
    install -d ${D}${sysconfdir}/init.d ${D}${sbindir} ${D}/data
    install -m 0755 ${S}/audioone-data.init ${D}${sysconfdir}/init.d/audioone-data
    install -m 0755 ${S}/audioone-mark-good.init ${D}${sysconfdir}/init.d/audioone-mark-good
    install -m 0755 ${S}/audioone-qspi ${D}${sbindir}/audioone-qspi
    install -m 0755 ${S}/audioone-dev ${D}${sbindir}/audioone-dev
    install -m 0644 ${S}/fw_env.config ${D}${sysconfdir}/fw_env.config
    # libubootenv falls back on this when the env in flash is blank
    ln -sf u-boot-xlnx-initial-env ${D}${sysconfdir}/u-boot-initial-env
    install -d -m 0750 ${D}${sysconfdir}/sudoers.d
    install -m 0440 ${S}/sudoers-bringup ${D}${sysconfdir}/sudoers.d/bringup
    # mark-good runs last in the multi-user runlevels
    install -d ${D}${sysconfdir}/rc2.d ${D}${sysconfdir}/rc3.d ${D}${sysconfdir}/rc4.d ${D}${sysconfdir}/rc5.d
    for r in 2 3 4 5; do
        ln -sf ../init.d/audioone-mark-good ${D}${sysconfdir}/rc$r.d/S99audioone-mark-good
    done
}

FILES:${PN} = " \
    ${sysconfdir}/init.d ${sysconfdir}/rc*.d ${sbindir} \
    ${sysconfdir}/fw_env.config ${sysconfdir}/u-boot-initial-env ${sysconfdir}/sudoers.d /data \
"
CONFFILES:${PN} = ""
RDEPENDS:${PN} = "python3-core python3-io e2fsprogs-e2fsck mtd-utils rauc sudo u-boot-xlnx-env"
