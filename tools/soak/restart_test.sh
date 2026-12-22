#!/bin/sh
# Board side, as petalinux: the S/PDIF restart splice test.
#   restart_test.sh DELAY FMT_FIX SPDIF_FIX [TRACE]
# Plays /home/petalinux/update/x1.raw, kills it after DELAY s, then plays /home/petalinux/update/y10.raw (both
# raw S24_LE 44.1k stereo), with spdifmon --trace recording the wire and the
# driver switches set as given. Prints the trace file and the driver log.
set -e
D=$1; FF=$2; SF=$3; TR=${4:-1}
p=/sys/module
w() { if [ -w "$1" ]; then echo "$2" > "$1"; else echo "$2" | sudo -n tee "$1" >/dev/null; fi; }
w $p/snd_soc_xlnx_formatter_pcm/parameters/fix "$FF"
w $p/snd_soc_xlnx_spdif/parameters/fix "$SF"
w $p/snd_soc_xlnx_formatter_pcm/parameters/trace "$TR"
w $p/snd_soc_xlnx_spdif/parameters/trace "$TR"
sudo -n spdifmon --trace 16 > /tmp/trace.out &
T=$!
sleep 1.5
A="aplay -q -D spdif_out -t raw -f S24_LE -r 44100 -c 2"
$A /home/petalinux/update/x1.raw &
P=$!
sleep "$D"
kill $P; wait $P 2>/dev/null || true
$A /home/petalinux/update/y10.raw
wait $T
cat /tmp/trace.out
sudo -n dmesg | grep -E "xlnx_fmt mm2s|xlnx_spdif|spdifmon trace" | tail -40
