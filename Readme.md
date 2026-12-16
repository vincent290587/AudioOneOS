# AudioOne

PetaLinux 2025.1 project (Linux side) for the MYIR Z-turn v2 (Zynq-7010): an
audio player (S/PDIF out) with a 480×272 RK043FN48H touchscreen. The
programmable logic (PL) comes from the Vivado project
[audio_fpga](../audio_fpga), and Linux loads it at runtime through the FPGA
manager.

## Layout

| Path | What it is |
|---|---|
| `design_1_wrapper.xsa` | Hardware description, a copy of `audio_fpga/design_1_wrapper.xsa` (`HARDWARE_PATH`) |
| `project-spec/configs/config`, `rootfs_config` | PetaLinux system and rootfs configuration |
| `project-spec/meta-user/recipes-bsp/device-tree/files/system-user.dtsi` | Base device tree: board and PS peripherals only (no PL nodes) |
| `project-spec/meta-user/recipes-bsp/device-tree/files/pl-custom.dtsi` | Additions to the PL overlay (sound card, S/PDIF ↔ formatter links, AXI IIC + touchscreen, AXI GPIO names) |
| `project-spec/meta-user/recipes-firmware/audio-fpga` | Firmware app: bitstream + overlay installed in `/lib/firmware/xilinx/audio-fpga/` |
| `project-spec/meta-user/recipes-kernel/linux` | Kernel config fragments |
| `project-spec/meta-user/recipes-user` | Audio apps: gmrender-resurrect, librespot, spotifyd, mdac |

Board peripherals in the base tree: Ethernet (GEM0), USB host (ULPI), SD,
QSPI flash (W25Q128), PS I2C0 (LM75 temperature, ADXL345 accelerometer), user
LEDs and the K1 key. Memory reservations: `0x3000_0000` (16 MiB DMA tests),
CMA 128 MiB at `0x3100_0000`, LCD framebuffer `0x3FC0_0000` (4 MiB, read by
the PL display pipeline).

## Build

```bash
source ../../petalinux20251/settings.sh
petalinux-build
petalinux-package boot --u-boot --force    # BOOT.BIN = FSBL + U-Boot (no bitstream)
```

Downloads and sstate are shared with the other PetaLinux projects in
`/mnt/hdd0/Sandbox/downloads` and `/mnt/hdd0/Sandbox/sstate-cache`.

### Updating the PL

1. Rebuild in `audio_fpga` (see its README) and copy its
   `design_1_wrapper.xsa` here.
2. `petalinux-config --get-hw-description=$PWD/design_1_wrapper.xsa --silentconfig`
3. If addresses, interrupts or IP settings changed, update `pl-custom.dtsi`.
4. `petalinux-build`

## PL loaded at runtime (FPGA manager)

`CONFIG_SUBSYSTEM_FPGA_MANAGER=y`: BOOT.BIN carries no bitstream and the base
`system.dtb` has no PL nodes. Until the overlay is loaded, the PL is
unconfigured: no audio, LCD, touchscreen or RGB LED.

- Anything that references a PL node goes in `pl-custom.dtsi`, never in
  `system-user.dtsi` (the base tree would fail to build).
- `device-tree.bbappend` sets `YAML_OVERLAY_CUSTOM_DTS = "pl-final.dts"` so
  the device-tree generator (DTG) includes `pl-custom.dtsi` in the overlay,
  and copies ours over the empty one DTG generates. The result is
  `images/linux/pl.dtbo`.
- The `audio-fpga` firmware app (class `dfx_dtg_zynq_full`) builds its own
  `audio-fpga.bin` (bootgen-processed) and `audio-fpga.dtbo` from the same
  XSA and `pl-custom.dtsi`; its `files/` are symlinks to them.

On the board, as root:

```bash
fpgautil -b /lib/firmware/xilinx/audio-fpga/audio-fpga.bin \
         -o /lib/firmware/xilinx/audio-fpga/audio-fpga.dtbo   # load
fpgautil -R -n full                                           # unload (lowercase: -n Full exits 0 and does nothing)
```

Check that it worked: `cat /sys/class/fpga_manager/fpga0/state` shows
`operating`, `aplay -l` lists the S/PDIF card, `i2cdetect -l` shows the AXI
IIC bus, and the touchscreen appears in `/proc/bus/input/devices`.

To try another bitstream with the same overlay, its file name must match
the overlay's `firmware-name` (`audio-fpga.bin`): `fpgautil` copies `-b`
into `/lib/firmware` under its own name.

Test a frame on the LCD: `~petalinux/lcd/fb_recv ~petalinux/lcd/colorbars.bin`
(writes RGB565 to the framebuffer at `0x3FC0_0000`).

### Board status (2026-12-16)

Checked on the board: bitstream + overlay load and unload; S/PDIF card
registers (`hw:0`); LCD shows the colour-bar frame; RGB LED via
`gpiochip1` (`ledB`/`ledG`/`ledR`); AXI IIC bus at 20 kHz; S/PDIF playback
(`aplay -D hw:0,0` of a 6 s 44.1 kHz tone runs in 6.0 s, formatter period
IRQs counting, rc=0).

S/PDIF needs two fixes, both in this tree:
- `&afi0`/`&afi1` in `pl-custom.dtsi` get the `xlnx,zynq-afi-fpga`
  compatible so `zynq-afi.c` binds and sets HP0 to 32 bits.
- `linux-xlnx/0001-xlnx_spdif-clear-fifo-flush.patch`: the driver sets the
  core's FIFO-flush bit at stream start and never clears it. The bit is not
  self-clearing, so `s_axis_tready` stays low and playback stalls after the
  first burst. The patch pulses it.

Only 44.1 kHz-family rates play (aud_clk is 45.1584 MHz).

Open:
- Touch (FT5336 at `0x38` on `i2c-2`) never acknowledges, so `edt_ft5x06`
  fails with `-EIO`. The controller side is fine (20 kHz, bus idle), so
  this is hardware: the ~35 cm ribbon, no external pull-ups, and the
  touch RST/power wiring. Add 2.2–4.7 kΩ pull-ups on SCL/SDA.
- The kernel's `edt-ft5x06` has no `focaltech,ft5336` match; the node
  also lists `edt,edt-ft5306`, which binds.
- Ethernet (`enx000a35001e53`): `meta-user/recipes-core/init-ifupdown`
  installs an `/etc/network/interfaces` whose `en*` stanza runs `udhcpc -b`
  instead of ifupdown's `udhcpc -n`, which gave up after 3 discovers while
  the gigabit link was still coming up. `project-spec/configs/init-ifupdown/`
  can't be used for this: `petalinux-build` regenerates that file. The
  recipe is in `SIGGEN_UNLOCKED_RECIPES` (`meta-user/conf/petalinuxbsp.conf`),
  or the eSDK's locked signatures take the stock package from sstate. A
  rootfs built before this boots with no IPv4 address.
- `sudo reboot` once left the board silent (no console output, no ping)
  until a power-cycle; not reproduced or explained yet.

## SD card

| Partition | Contents |
|---|---|
| p1, FAT32 | `BOOT.BIN`, `boot.scr`, `image.ub` (kernel + `system.dtb`) |
| p2, ext4 | rootfs (`root=/dev/mmcblk0p2`) |

Updating a card from `images/linux/`: copy `BOOT.BIN`, `boot.scr` and
`image.ub` to p1, then either write `rootfs.ext4` to p2 or extract
`rootfs.tar.gz` into it. The rootfs is what carries the overlay firmware and
`fpgautil`, so both partitions have to come from the same build.
