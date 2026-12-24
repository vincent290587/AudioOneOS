#!/bin/sh
# The PC tests: the daemons' logic with a fake board, and nothing private in
# git; the library page in headless Chrome, if there is one; with --fpga also audio_fpga's testbenches (a few minutes).
cd "$(dirname "$0")/unit" || exit 1
/usr/bin/python3 -B -m unittest || exit 1
! command -v node > /dev/null || node ../web/run.mjs || exit 1
[ "$1" != --fpga ] || exec "${AUDIO_FPGA:-../../../audio_fpga}/sim/run.sh"
