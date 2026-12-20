SUMMARY = "AudioOne recovery initramfs (QSPI)"
DESCRIPTION = "Busybox, dropbear and the tools to rebuild the SD card: \
sfdisk, mke2fs, e2fsck, fw_setenv. docs/ab-update-spec.md."
LICENSE = "MIT"

PACKAGE_INSTALL = " \
    audioone-recovery-init \
    busybox busybox-udhcpc \
    dropbear \
    base-files base-passwd \
    e2fsprogs-mke2fs e2fsprogs-e2fsck e2fsprogs-tune2fs \
    util-linux-sfdisk \
    u-boot-fw-utils u-boot-xlnx-env \
"
IMAGE_FEATURES = ""
IMAGE_LINGUAS = ""
NO_RECOMMENDATIONS = "1"
# PetaLinux sets the image types globally (cpio.gz among them)
IMAGE_NAME_SUFFIX = ""
IMAGE_ROOTFS_SIZE = "8192"
IMAGE_ROOTFS_EXTRA_SPACE = "0"
# no kernel modules or package manager in a RAM disk
PACKAGE_EXCLUDE = "kernel-image-* kernel-module-*"

inherit core-image

# the fw_env.config of the full system (QSPI env partitions)
ROOTFS_POSTPROCESS_COMMAND += "recovery_fw_env;"
recovery_fw_env() {
    printf '/dev/mtd2\t0x0\t0x10000\t0x10000\n/dev/mtd3\t0x0\t0x10000\t0x10000\n' > ${IMAGE_ROOTFS}${sysconfdir}/fw_env.config
    # libubootenv falls back on this when the env in flash is blank
    ln -sf u-boot-xlnx-initial-env ${IMAGE_ROOTFS}${sysconfdir}/u-boot-initial-env
}
