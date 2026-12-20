SUMMARY = "AudioOne recovery system: /init and root's SSH key"
LICENSE = "MIT"
LIC_FILES_CHKSUM = "file://${COMMON_LICENSE_DIR}/MIT;md5=0835ade698e0bcf8506ecda2f7b4f302"

SRC_URI = "file://init"
S = "${WORKDIR}"

# The developer PC's public key (spec: Recovery system); kept outside the
# repository with the other board files.
RECOVERY_AUTHORIZED_KEYS ?= "${@os.path.expanduser('~/.config/audioone/board/authorized_keys')}"
do_install[file-checksums] += "${RECOVERY_AUTHORIZED_KEYS}:True"

do_install() {
    install -m 0755 ${S}/init ${D}/init
    install -d -m 0700 ${D}${ROOT_HOME}/.ssh
    install -m 0600 ${RECOVERY_AUTHORIZED_KEYS} ${D}${ROOT_HOME}/.ssh/authorized_keys
}

FILES:${PN} = "/init ${ROOT_HOME}/.ssh"
