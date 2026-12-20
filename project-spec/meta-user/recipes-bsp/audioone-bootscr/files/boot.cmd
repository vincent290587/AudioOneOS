# AudioOne boot script: QSPI 0x320000 (docs/ab-update-spec.md).
# Build: mkimage -A arm -T script -C none -n AudioOne -d boot.cmd boot.scr
#
# Slots: A = mmcblk0p1, B = mmcblk0p2, each with /boot/zImage and
# /boot/system.dtb. RAUC's U-Boot interface: BOOT_ORDER, BOOT_x_LEFT.
# Recovery: the FIT image at QSPI 0x330000 (kernel, DT, initramfs).

setenv recovery_off 0x330000
setenv kaddr 0x02000000
setenv daddr 0x01f00000
setenv faddr 0x10000000
setenv cons "console=ttyPS0,115200 earlycon"

# boot the recovery FIT from QSPI; ${why} says why. Recovery runs no
# watchdog daemon: stop the Zynq SWDT (key 0xABC, WDEN 0), which a reboot
# from Linux can leave running.
setenv boot_recovery 'echo "AudioOne: recovery (${why})"; mw.l 0xf8005000 0x00abc000; sf probe 0 0 0 && sf read ${faddr} ${recovery_off} 0x1000 && fdt addr ${faddr} && fdt header get fitsize totalsize && sf read ${faddr} ${recovery_off} ${fitsize} && setenv bootargs "${cons} audioone.recovery=${why}" && bootm ${faddr}; echo "AudioOne: no recovery image"'

test -n "${BOOT_ORDER}" || setenv BOOT_ORDER "A B"
test -n "${BOOT_A_LEFT}" || setenv BOOT_A_LEFT 3
test -n "${BOOT_B_LEFT}" || setenv BOOT_B_LEFT 3

# K1 (MIO 50) reads 0 while pressed; gpio input returns the level
if gpio input 50; then
	setenv why k1
	run boot_recovery
fi

mmc rescan
for BOOT_SLOT in "${BOOT_ORDER}"; do
	setenv sp
	if test "x${BOOT_SLOT}" = "xA"; then
		if test ${BOOT_A_LEFT} -gt 0; then
			setexpr BOOT_A_LEFT ${BOOT_A_LEFT} - 1
			setenv sp 1
		fi
	fi
	if test "x${BOOT_SLOT}" = "xB"; then
		if test ${BOOT_B_LEFT} -gt 0; then
			setexpr BOOT_B_LEFT ${BOOT_B_LEFT} - 1
			setenv sp 2
		fi
	fi
	if test -n "${sp}"; then
		saveenv
		echo "AudioOne: slot ${BOOT_SLOT} (mmcblk0p${sp}); tries left A ${BOOT_A_LEFT}, B ${BOOT_B_LEFT}"
		if ext4load mmc 0:${sp} ${kaddr} /boot/zImage && ext4load mmc 0:${sp} ${daddr} /boot/system.dtb; then
			setenv bootargs "${cons} root=/dev/mmcblk0p${sp} ro rootwait panic=5 rauc.slot=${BOOT_SLOT}"
			bootz ${kaddr} - ${daddr}
		fi
		echo "AudioOne: slot ${BOOT_SLOT} has no kernel"
		if test "x${BOOT_SLOT}" = "xA"; then
			setenv BOOT_A_LEFT 0
		else
			setenv BOOT_B_LEFT 0
		fi
		saveenv
	fi
done

# no slot left: give both slots their tries back for the next power-on
setenv BOOT_A_LEFT 3
setenv BOOT_B_LEFT 3
saveenv
setenv why no-slot
run boot_recovery
