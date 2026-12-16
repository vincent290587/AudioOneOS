#!/bin/sh
# Make a copy of the audio-board overlay for a Z-turn without the audio board:
# the CR45/CR49 oscillator rates become 0, so the clock muxes keep the
# internal MMCM (44.1 kHz family only; 48 kHz-family streams fail cleanly in
# hw_params instead of stalling on a clock that doesn't run).
#
#   tools/noboard-dtbo.sh <audio-fpga.dtbo> <audio-fpga-noboard.dtbo>
#
# On the board, install it and point audiohub at it:
#   /lib/firmware/xilinx/audio-fpga-noboard/audio-fpga-noboard.dtbo
#   echo DTBO=/lib/firmware/xilinx/audio-fpga-noboard/audio-fpga-noboard.dtbo \
#       > /etc/default/audiohub
set -e
[ $# -eq 2 ] || { sed -n '2,12p' "$0"; exit 1; }
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
dtc -q -I dtb -O dts -o "$tmp/in.dts" "$1"
awk '/audio-osc-4[59]m \{/ { f = 1 }
     f && /clock-frequency/ { sub(/<0x[0-9a-f]+>/, "<0x00>"); f = 0 }
     { print }' "$tmp/in.dts" > "$tmp/out.dts"
n=$(diff "$tmp/in.dts" "$tmp/out.dts" | grep -c '^>' || true)
[ "$n" -eq 2 ] || { echo "expected 2 oscillator nodes, changed $n" >&2; exit 1; }
dtc -q -@ -I dts -O dtb -o "$2" "$tmp/out.dts"
echo "wrote $2"
