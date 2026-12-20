SUMMARY = "AudioOne recovery FIT image for QSPI: kernel, DT and initramfs"
DESCRIPTION = "recovery.ub, written to QSPI 0x330000 (13 MB at most) by \
audioone-qspi. docs/ab-update-spec.md."
LICENSE = "MIT"
LIC_FILES_CHKSUM = "file://${COMMON_LICENSE_DIR}/MIT;md5=0835ade698e0bcf8506ecda2f7b4f302"

SRC_URI = "file://recovery.its"
S = "${WORKDIR}"

DEPENDS = "u-boot-mkimage-native dtc-native"
do_compile[depends] += " \
    audioone-recovery-image:do_image_complete \
    virtual/kernel:do_deploy \
    device-tree:do_deploy \
"

inherit deploy

do_compile() {
    cp ${DEPLOY_DIR_IMAGE}/zImage ${B}/zImage
    cp ${DEPLOY_DIR_IMAGE}/system.dtb ${B}/system.dtb
    cp ${DEPLOY_DIR_IMAGE}/audioone-recovery-image-${MACHINE}.cpio.gz ${B}/recovery.cpio.gz
    cd ${B} && mkimage -f recovery.its recovery.ub
    size=$(stat -c %s ${B}/recovery.ub)
    bbnote "recovery.ub: $size bytes (QSPI region: 13434880)"
    test $size -le 13434880 || bbfatal "recovery.ub is $size bytes, more than its QSPI region"
}

do_install[noexec] = "1"

do_deploy() {
    install -m 0644 ${B}/recovery.ub ${DEPLOYDIR}/audioone-recovery.ub
}
addtask deploy after do_compile before do_build
