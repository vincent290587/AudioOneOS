# AudioOne

PetaLinux 2025.1 project (Linux side) for the MYIR Z-turn v2 (Zynq-7010).
The programmable logic (PL) comes from the Vivado project
[audio_fpga](../audio_fpga), and Linux loads it at runtime through the FPGA
manager.

**Branch `audio-board`:** an audio hub. The audio board (plugged into the IO
cape's J3) brings three inputs (S/PDIF in, a USB-to-I2S interface on its H1
header, a Bluetooth module) that the PL captures to DDR, plus the S/PDIF
output; network sources (Spotify Connect, UPnP, AirPlay) play from Linux. The
LCD and touchscreen are gone: J3 shares its pins with the LCD connector. The
LCD version is on branch `fpga-overlay`. Plan and status:
`audio_fpga/docs/audio-board-plan.md`.

## Layout

| Path | What it is |
|---|---|
| `design_1_wrapper.xsa` | Hardware description, a copy of `audio_fpga/design_1_wrapper.xsa` (`HARDWARE_PATH`) |
| `project-spec/configs/config`, `rootfs_config` | PetaLinux system and rootfs configuration |
| `project-spec/meta-user/recipes-bsp/device-tree/files/system-user.dtsi` | Base device tree: board and PS peripherals only (no PL nodes) |
| `project-spec/meta-user/recipes-bsp/device-tree/files/pl-custom.dtsi` | Additions to the PL overlay (formatter ↔ S/PDIF/I2S links for the sound cards, GPIO line names, nRF UART, AFI) |
| `project-spec/meta-user/recipes-firmware/audio-fpga` | Firmware app: bitstream + overlay installed in `/lib/firmware/xilinx/audio-fpga/` |
| `project-spec/meta-user/recipes-kernel/linux` | Kernel config fragments |
| `project-spec/meta-user/recipes-user` | Audio apps: gmrender-resurrect, librespot, spotifyd, mdac |

Board peripherals in the base tree: Ethernet (GEM0), USB host (ULPI), SD,
QSPI flash (W25Q128), PS I2C0 (LM75 temperature, ADXL345 accelerometer), user
LEDs and the K1 key. Memory reservations: `0x3000_0000` (16 MiB DMA tests),
CMA 128 MiB at `0x3100_0000`, `0x3FC0_0000` (4 MiB, the LCD framebuffer on
the LCD branch; unused here).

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
unconfigured: no audio, audio-board GPIOs, nRF UART or RGB LED.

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
`operating`, and:

| Check | Expected |
|---|---|
| `aplay -l` | `xlnx-spdif-snd-card-0`, playback (S/PDIF out) |
| `arecord -l` | `xlnx-spdif-snd-card-0` capture (S/PDIF in), `xlnx-i2s-snd-card-0`/`-1` (H1 USB interface, BT module) |
| `gpioinfo` | `h1_mute` … `h1_f3`, `nrf_swdio`/`nrf_swdclk`; `ox2_from_tx`, `out_bypass`, `txclk_osc`, `txclk_48k`; `ledB`/`ledG`/`ledR` |
| `ls /dev/ttyS*` | the nRF52 UART (AXI 16550 at `0x8122_0000`) |

The formatter driver builds the cards itself from each formatter's
`xlnx,tx`/`xlnx,rx` links (`sound/soc/xilinx/xlnx_pl_snd_card.c`); a
`simple-audio-card` node isn't needed.

Don't set `txclk_osc` without the audio board fitted: the TX clock mux
would switch to a stopped oscillator and stall until the PL is reloaded.

To try another bitstream with the same overlay, its file name must match
the overlay's `firmware-name` (`audio-fpga.bin`): `fpgautil` copies `-b`
into `/lib/firmware` under its own name.

### Board status (2026-12-16, LCD design on `fpga-overlay`)

Audio-board design, loaded on the board without the audio board fitted
(2026-12-16, kernel with the 8250 driver and both S/PDIF patches):
- Overlay loads; `aplay -l`/`arecord -l` show the S/PDIF card (playback and
  capture) and both I2S capture cards; `gpioinfo` shows every line name.
  Card numbers change between loads, so pick cards by name, not number.
- S/PDIF playback still works on the internal clock (6 s tone in 6.03 s,
  period IRQs counting).
- nRF UART: the AXI 16550 probes as `/dev/ttyS0` (mmio 0x81221000).
- I2S capture with no source: `arecord` fails with EIO, as expected.
- S/PDIF capture with no source used to hang the board. Cause, caught with
  the lockup detectors below: `xlnx_spdif_trigger` slept up to 40 ms waiting
  for channel status, under the PCM spinlock ("BUG: scheduling while
  atomic", then an oops and a hang).
  `0002-xlnx_spdif-detect-rx-stream-in-prepare.patch` moves the wait to
  `.prepare`. Capture with no source now fails cleanly with EIO, and the
  board stays up.
  Still to check with a real source: with no input the receiver raises its
  channel-status interrupt once per attempt anyway, so the "no stream"
  test passes when it shouldn't.

Debugging aids in `audio-board.cfg`: SysRq over the serial console, the
soft-lockup, buddy hard-lockup and hung-task detectors (all panic), and a
reboot 10 s after a panic, so a hang reboots the board by itself.

Checked on the board: bitstream + overlay load and unload; S/PDIF card
registers (`hw:0`); LCD shows the colour-bar frame; RGB LED via
`gpiochip1` (`ledB`/`ledG`/`ledR`); AXI IIC bus at 20 kHz; S/PDIF playback
(`aplay -D hw:0,0` of a 6 s 44.1 kHz tone runs in 6.0 s, formatter period
IRQs counting, rc=0).

S/PDIF needs three fixes, all in this tree:
- `&afi0` in `pl-custom.dtsi` gets the `xlnx,zynq-afi-fpga` compatible so
  `zynq-afi.c` binds and sets HP0 to 32 bits.
- `linux-xlnx/0001-xlnx_spdif-clear-fifo-flush.patch`: the driver sets the
  core's FIFO-flush bit at stream start and never clears it. The bit is not
  self-clearing, so `s_axis_tready` stays low and playback stalls after the
  first burst. The patch pulses it.
- `linux-xlnx/0002-xlnx_spdif-detect-rx-stream-in-prepare.patch`: the RX
  stream detection slept in `.trigger` (atomic) and hung the board; it now
  runs in `.prepare`.

Only 44.1 kHz-family rates play for now (the TX clock defaults to the
45.1584 MHz MMCM). With the audio board, the PL can switch the TX to the
board's 49.152 MHz oscillator for the 48 kHz family; the kernel side of that
is still to do (see the plan).

Open:
- LCD branch only: touch (FT5336 at `0x38`) never acknowledges; it needs
  2.2–4.7 kΩ pull-ups on SCL/SDA.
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
