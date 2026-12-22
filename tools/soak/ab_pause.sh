# A/B: formatter fix 0 vs 8, burst hunt on a test gmrender (port 49500)
S=/tmp/claude-1000/s/392626628097/scratchpad
cd /mnt/hdd0/Sandbox/2025/AudioOne/tools/soak
start() {
  ssh petalinux@192.168.1.47 "[ -f /tmp/gmrtest/pid ] && kill -9 \$(cat /tmp/gmrtest/pid); sleep 1
    echo $1 | sudo -n tee /sys/module/snd_soc_xlnx_formatter_pcm/parameters/fix >/dev/null
    echo 1 | sudo -n tee /sys/module/snd_soc_xlnx_formatter_pcm/parameters/trace >/dev/null
    mkdir -p /tmp/gmrtest; cd /tmp/gmrtest
    nohup gmediarender -f GmrTest -u 00000000000000000000000000c0ffee -p 49500 --logfile /tmp/gmrtest/gmr-$1.log --gstout-audiopipe='audioconvert dithering=none noise-shaping=none ! alsasink device=spdif_out' --gstout-initial-volume-db=0 >/dev/null 2>&1 & echo \$! > /tmp/gmrtest/pid
    sleep 3; cat /sys/module/snd_soc_xlnx_formatter_pcm/parameters/fix"
}
echo "== fix 0 $(date +%T)"; start 0
GMR_PORT=49500 /usr/bin/python3 stall_hunt.py $S/short_alb.json 60 burst > $S/ab0.txt 2>&1
echo "fix 0: rounds $(grep -c 'PLAYING hw_ptr\|STOPPED hw_ptr\|hw_ptr' $S/ab0.txt), $(grep -c STALL $S/ab0.txt) stall"
grep -A8 "state:" $S/ab0.txt | head -4
echo "== fix 8 $(date +%T)"; start 8
GMR_PORT=49500 /usr/bin/python3 stall_hunt.py $S/short_alb.json 150 burst > $S/ab8.txt 2>&1
echo "fix 8: rounds $(grep -c 'hw_ptr \[' $S/ab8.txt), $(grep -c STALL $S/ab8.txt) stall"
grep -A8 "state:" $S/ab8.txt | head -4
ssh petalinux@192.168.1.47 "kill -9 \$(cat /tmp/gmrtest/pid); sudo -n dmesg | grep -c 'xlnx_fmt mm2s stop.*\[3\]'"
