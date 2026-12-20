#!/bin/sh
# AudioOne A/B updates from the PC (docs/ab-update-spec.md).
#
#   tools/ab-update.sh [--host H] BUNDLE.raucb
#       Normal update: copy the bundle to the board, rauc install it into
#       the other slot (sudo in your terminal), reboot, and check that the
#       board came back on the new slot and marked it good.
#
#   tools/ab-update.sh [--host H] --recover [--yes] BUNDLE.raucb
#       The board runs the QSPI recovery system (K1 at power-on, both slots
#       failed, or no card). Verifies the bundle here, then over SSH as root:
#       partitions the card (slot A, slot B, data), writes the root image to
#       both slots, creates /data with the saved SSH host keys and the
#       authorized key, resets the boot counters and reboots into slot A.
#       ERASES THE SD CARD (asks first, unless --yes).
#
# Board files kept on the PC: ~/.config/audioone/board/ (authorized_keys,
# ssh/ssh_host_* to restore the board's host key).
set -eu

HOST=192.168.1.47
RECOVER=no
YES=no
while [ $# -gt 1 ]; do
	case "$1" in
	--host) HOST=$2; shift 2 ;;
	--recover) RECOVER=yes; shift ;;
	--yes) YES=yes; shift ;;
	*) break ;;
	esac
done
[ $# -eq 1 ] || { sed -n '2,22p' "$0"; exit 2; }
BUNDLE=$1
[ -f "$BUNDLE" ] || { echo "no bundle $BUNDLE"; exit 1; }

BOARD=~/.config/audioone/board
KEYRING=~/.config/audioone/rauc/ca.cert.pem
TOP=$(cd "$(dirname "$0")/.." && pwd)
NATIVE=$TOP/build/tmp/sysroots-components/x86_64
# rauc-native and squashfs-tools-native from the PetaLinux build
for p in rauc-native squashfs-tools-native; do
	PATH=$NATIVE/$p/usr/bin:$NATIVE/$p/usr/sbin:$PATH
done
export PATH

if [ $RECOVER = no ]; then
	# ---------------------------------------------------------- update ---
	SSH="ssh -o ConnectTimeout=10 petalinux@$HOST"
	name=$(basename "$BUNDLE")
	echo "== copying $name"
	# ~ is on /data (bind mount) and petalinux's own: room for the bundle
	$SSH 'mkdir -p ~/update'
	scp -q "$BUNDLE" "petalinux@$HOST:update/$name"
	before=$($SSH "sed -n 's/.*rauc\.slot=\([AB]\).*/\1/p' /proc/cmdline")
	echo "== installing (running slot: $before)"
	ssh -t petalinux@$HOST "sudo rauc install ~/update/$name; rc=\$?; rm -f ~/update/$name; exit \$rc"
	echo "== rebooting"
	$SSH "sudo -n reboot" || true
	sleep 20
	for i in $(seq 1 60); do
		$SSH true 2>/dev/null && break
		sleep 5
	done
	after=$($SSH "sed -n 's/.*rauc\.slot=\([AB]\).*/\1/p' /proc/cmdline")
	echo "== running slot: $after (was $before); waiting for mark-good"
	for i in $(seq 1 30); do
		st=$($SSH "cat /run/audioone-mark-good 2>/dev/null")
		case "$st" in good|bad*) break ;; esac
		sleep 5
	done
	$SSH "rauc status" || true
	if [ "$after" != "$before" ] && [ "$st" = good ]; then
		echo "== update OK: slot $after marked good"
	else
		echo "== update FAILED: slot $after, mark-good: $st"
		exit 1
	fi
	exit 0
fi

# --------------------------------------------------------------- recover ---
RSSH="ssh -o ConnectTimeout=10 -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR root@$HOST"
TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT

echo "== verifying the bundle"
rauc --keyring="$KEYRING" info "$BUNDLE" | sed -n '1,12p'
rauc --keyring="$KEYRING" extract "$BUNDLE" "$TMP/b" >/dev/null
IMG=$(ls "$TMP"/b/*.ext4 | head -1)
[ -f "$IMG" ] || { echo "no ext4 image in the bundle"; exit 1; }
echo "   root image: $(basename "$IMG"), $(stat -c %s "$IMG") bytes"

$RSSH 'grep -q audioone.recovery /proc/cmdline' \
	|| { echo "$HOST is not running the recovery system"; exit 1; }
echo "== the card in the board:"
$RSSH 'cat /sys/block/mmcblk0/size >/dev/null && sfdisk -l /dev/mmcblk0' \
	|| { echo "no SD card"; exit 1; }
if [ $YES = yes ]; then
	ans=yes
else
	printf "ERASE this card and install? [yes/N] "
	read ans
fi
[ "$ans" = yes ] || { echo "nothing done"; exit 1; }

echo "== partitioning: slot A 3 GB, slot B 3 GB, data the rest"
$RSSH 'sfdisk -q --wipe always /dev/mmcblk0' <<'EOF'
label: dos
start=2048, size=3G, type=83
size=3G, type=83
type=83
EOF
$RSSH 'sleep 1; ls /dev/mmcblk0p1 /dev/mmcblk0p2 /dev/mmcblk0p3 >/dev/null'

for p in 1 2; do
	echo "== writing the root image to mmcblk0p$p"
	gzip -1 -c "$IMG" | $RSSH "gunzip -c | dd of=/dev/mmcblk0p$p bs=1M 2>/dev/null && sync && e2fsck -fn /dev/mmcblk0p$p >/dev/null && echo '   checked'"
done

echo "== creating /data"
$RSSH 'mke2fs -q -t ext4 -L data /dev/mmcblk0p3 && mkdir -p /mnt && mount /dev/mmcblk0p3 /mnt &&
	mkdir -p /mnt/ssh /mnt/home/petalinux/.ssh /mnt/etc /mnt/rauc /mnt/update && chmod 700 /mnt/ssh'
if ls "$BOARD"/ssh/ssh_host_*_key >/dev/null 2>&1; then
	tar -C "$BOARD/ssh" -cf - . | $RSSH 'tar -C /mnt/ssh -xf - && chown -R 0:0 /mnt/ssh && chmod 600 /mnt/ssh/*_key'
	echo "   SSH host keys restored"
fi
# petalinux's uid/gid in the image: 1000 (PetaLinux default)
$RSSH 'cat > /mnt/home/petalinux/.ssh/authorized_keys && chmod 700 /mnt/home/petalinux/.ssh &&
	chmod 600 /mnt/home/petalinux/.ssh/authorized_keys && chown -R 1000:1000 /mnt/home/petalinux &&
	umount /mnt' < "$BOARD/authorized_keys"

echo "== boot counters: slot A first"
# Never create the env from Linux: the default env libubootenv would write
# lacks what U-Boot sets at run time (scriptaddr, script_offset_f, QSPI-first
# boot_targets) and the board would stop at the U-Boot prompt. A blank env is
# fine (U-Boot's default + the script's "A B", 3 tries); a valid one (U-Boot
# saved it) only gets the counters.
$RSSH 'if fw_printenv BOOT_ORDER 2>&1 | grep -q "Cannot read environment"; then
	echo "   env blank: U-Boot defaults apply"
else
	fw_setenv BOOT_ORDER "A B" && fw_setenv BOOT_A_LEFT 3 && fw_setenv BOOT_B_LEFT 3 &&
	fw_printenv BOOT_ORDER BOOT_A_LEFT BOOT_B_LEFT
fi'
echo "== rebooting into slot A"
$RSSH 'sync; reboot -f' || true
echo "   then: ssh petalinux@$HOST 'rauc status; cat /run/audioone-mark-good'"
