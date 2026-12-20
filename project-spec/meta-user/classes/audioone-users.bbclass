# AudioOne: the read-only root can't save a password change, so the image
# must carry petalinux's password instead of PetaLinux's "change it at first
# login" (passwd-expire). The hash comes from the board at the migration and
# stays on the PC (docs/ab-update-spec.md); without it the build warns and
# keeps PetaLinux's default.
AUDIOONE_PASSWD_HASH_FILE ?= "${@os.path.expanduser('~/.config/audioone/board/petalinux.hash')}"
# After do_rootfs: PetaLinux's own user setup (extrausers' set_user_group,
# "useradd -p '' petalinux; passwd-expire petalinux") runs late in do_rootfs
# and would undo this.
do_image[file-checksums] += "${AUDIOONE_PASSWD_HASH_FILE}:True"
IMAGE_PREPROCESS_COMMAND:append = " audioone_petalinux_password"

python audioone_petalinux_password () {
    import os, time
    path = d.getVar('AUDIOONE_PASSWD_HASH_FILE')
    if not os.path.exists(path):
        bb.warn("%s missing: petalinux keeps PetaLinux's expired password, "
                "which a read-only root can't change" % path)
        return
    with open(path) as f:
        h = f.read().strip()
    if not h.startswith('$') or ':' in h:
        bb.fatal("%s doesn't look like a crypt(3) hash" % path)
    shadow = os.path.join(d.getVar('IMAGE_ROOTFS'), 'etc/shadow')
    days = str(int(time.time() // 86400))
    out = []
    with open(shadow) as f:
        lines = f.read().splitlines()
    for line in lines:
        f = line.split(':')
        if f[0] == 'petalinux':
            f[1], f[2] = h, days
        out.append(':'.join(f))
    with open(shadow, 'w') as f:
        f.write('\n'.join(out) + '\n')
}
