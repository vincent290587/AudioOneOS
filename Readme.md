
# Intro

PL Vivado project targetted at MYIR v2 Zynq 7010

## Peripherals

- Board peripherals
- RK043FN48H Touchscreen from st735dk

## Startup

```bash
source ../../petalinux20251/settings.sh
```

## PL loaded at runtime (FPGA manager)

The bitstream is not in BOOT.BIN; Linux loads it with its device-tree overlay.

- `CONFIG_SUBSYSTEM_FPGA_MANAGER=y`: the base `system.dtb` has no PL nodes.
- PL device-tree additions (sound card, S/PDIF ↔ formatter links, AXI IIC
  touchscreen, AXI GPIO names) live in
  `project-spec/meta-user/recipes-bsp/device-tree/files/pl-custom.dtsi`,
  not in `system-user.dtsi`.
- Firmware app `recipes-firmware/audio-fpga` (dfx_dtg_zynq_full) builds
  `/lib/firmware/xilinx/audio-fpga/audio-fpga.{bin,dtbo}` from
  `design_1_wrapper.xsa` + `pl-custom.dtsi` (both symlinked, one source).

Update the PL: copy `audio_fpga/design_1_wrapper.xsa` here, then
`petalinux-config --get-hw-description=$PWD/design_1_wrapper.xsa --silentconfig`
and `petalinux-build`.

On the board:

```bash
fpgautil -b /lib/firmware/xilinx/audio-fpga/audio-fpga.bin \
         -o /lib/firmware/xilinx/audio-fpga/audio-fpga.dtbo   # load
fpgautil -R -n Full                                           # unload
```

Boot image without bitstream:
`petalinux-package boot --u-boot --output images/linux/BOOT.BIN`
