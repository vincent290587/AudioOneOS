#!/bin/sh
# AudioOne A/B migration, steps 1-2 (docs/ab-update-spec.md, Migration).
# Run on the PC while the board still boots from SD:
#
#   tools/migrate-board.sh [--host H] prepare BOOT.BIN BOOT.SCR RECOVERY.UB [IMAGE.UB]
#
# One sudo session on the board (in your terminal) that:
#   1. saves what the new system must keep: the SSH host keys, petalinux's
#      password hash and /home/petalinux (fetched to ~/.config/audioone/board/);
#   2. if IMAGE.UB is given, installs it as the SD system's kernel (the old
#      one is kept as image.ub.pre-ab on the boot partition);
#   3. writes the boot firmware, the boot script and the recovery image to
#      QSPI (the old flash contents are saved on the board first).
# Nothing changes in how the board boots while the jumper selects SD.
set -eu
HOST=192.168.1.47
[ "${1:-}" = --host ] && { HOST=$2; shift 2; }
[ "${1:-}" = prepare ] && [ $# -ge 4 ] || { sed -n '2,16p' "$0"; exit 2; }
shift
BOARD=~/.config/audioone/board
TOP=$(cd "$(dirname "$0")/.." && pwd)
M=/home/petalinux/migrate

ssh petalinux@$HOST "rm -rf $M; mkdir -p $M"
scp -q "$TOP/project-spec/meta-user/recipes-user/audioone-ab/files/audioone-qspi" \
	"$1" "$2" "$3" ${4:+"$4"} "petalinux@$HOST:$M/"
cd "$(dirname "$1")"
B=$(basename "$1"); S=$(basename "$2"); R=$(basename "$3"); K=${4:+$(basename "$4")}
cat > /tmp/migrate-step.$$ <<EOF
#!/bin/sh
set -e
cd $M
echo "== 1. backup"
mkdir -p backup
cp -a /etc/ssh/ssh_host_* backup/
awk -F: '\$1=="petalinux"{print \$2}' /etc/shadow > backup/petalinux.hash
tar -C /home -czf backup/home.tgz --exclude=petalinux/migrate petalinux
chown -R petalinux:petalinux backup; chmod 700 backup
if [ -n "$K" ]; then
	echo "== 2. SD kernel"
	BOOT=/run/media/mmcblk0p1
	[ -f \$BOOT/image.ub.pre-ab ] || cp \$BOOT/image.ub \$BOOT/image.ub.pre-ab
	cp $K \$BOOT/image.ub.new && sync && mv \$BOOT/image.ub.new \$BOOT/image.ub && sync
	sha256sum \$BOOT/image.ub
fi
echo "== 3. QSPI"
python3 audioone-qspi write --boot $B --bootscr $S --recovery $R --erase-env --yes
python3 audioone-qspi status
echo "== done; reboot when convenient (the new kernel needs it)"
EOF
scp -q /tmp/migrate-step.$$ "petalinux@$HOST:$M/step.sh"
rm -f /tmp/migrate-step.$$
ssh -t petalinux@$HOST "sudo sh $M/step.sh"

mkdir -p "$BOARD/ssh" && chmod 700 "$BOARD" "$BOARD/ssh"
scp -q "petalinux@$HOST:$M/backup/ssh_host_*" "$BOARD/ssh/"
scp -q "petalinux@$HOST:$M/backup/petalinux.hash" "petalinux@$HOST:$M/backup/home.tgz" "$BOARD/"
chmod 600 "$BOARD"/ssh/*_key "$BOARD/petalinux.hash"
grep -q '^\$' "$BOARD/petalinux.hash" || { echo "petalinux.hash looks wrong"; exit 1; }
ssh petalinux@$HOST "rm -rf $M/backup"
echo "== saved in $BOARD:"
ls -l "$BOARD" "$BOARD/ssh"
