SUMMARY = "AudioOne RAUC update bundle: the whole root filesystem of a slot"
DESCRIPTION = "docs/ab-update-spec.md. One slot class, rootfs: the image's \
ext4, with the kernel, device tree and PL bitstream/overlay inside."
LICENSE = "MIT"

inherit bundle

RAUC_BUNDLE_COMPATIBLE = "AudioOne-zturn7010"
RAUC_BUNDLE_VERSION = "${DISTRO_VERSION}-${DATETIME}"
RAUC_BUNDLE_VERSION[vardepsexclude] = "DATETIME"
RAUC_BUNDLE_DESCRIPTION = "AudioOne system"
RAUC_BUNDLE_FORMAT = "verity"

RAUC_BUNDLE_SLOTS = "rootfs"
RAUC_SLOT_rootfs = "petalinux-image-minimal"
RAUC_SLOT_rootfs[fstype] = "ext4"
# PetaLinux names images without the ".rootfs" suffix
RAUC_SLOT_rootfs[file] = "petalinux-image-minimal-${MACHINE}.ext4"

# The signing key never enters the repository (spec: Signing).
RAUC_KEY_FILE = "${@os.path.expanduser('~/.config/audioone/rauc/development-1.key.pem')}"
RAUC_CERT_FILE = "${@os.path.expanduser('~/.config/audioone/rauc/development-1.cert.pem')}"
RAUC_KEYRING_FILE = "${@os.path.expanduser('~/.config/audioone/rauc/ca.cert.pem')}"
