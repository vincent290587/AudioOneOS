#!/bin/bash
# checkup.sh [--keep] [HOST]: what happened to AudioOne since the last checkup.
#
# Prints the caretaker's report and copies the logbook to
# ~/AudioOne-checkups/<date>. Then the running totals start anew, unless
# --keep is given (just a look). Needs no password.
set -e
keep=; [ "$1" = --keep ] && { keep=1; shift; }
host=${1:-audioone.local}
ssh=(ssh -o BatchMode=yes -o ConnectTimeout=10 -o HostKeyAlias=192.168.1.47 "petalinux@$host")
dir=${CHECKUPS:-$HOME/AudioOne-checkups}/$(date +%Y%m%d-%H%M%S)

report=$("${ssh[@]}" caretaker report) || { echo "$host doesn't answer, or has no caretaker"; exit 1; }
echo "$report"
mkdir -p "$dir"
echo "$report" > "$dir/report.txt"
"${ssh[@]}" 'cd /data/log && tar cz caretaker' | tar xz -C "$dir"
echo
echo "Logbook copied to $dir"
if [ -z "$keep" ]; then
	"${ssh[@]}" caretaker checked
	echo "New totals start now."
fi
