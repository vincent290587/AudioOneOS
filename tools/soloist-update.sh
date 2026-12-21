#!/bin/sh
# Install or update Spotify Soloist on AudioOne (Spotify Connect).
#
#   tools/soloist-update.sh [--host H] soloist_release_arm32.tar.gz
#
# Soloist isn't in the image: Spotify asks not to redistribute it, and each
# build expires after 90 days. Download the ARMv7/ARM32 Linux build from
# developer.spotify.com (Soloist, "Downloads and updates"), then run this:
# it copies the binary to ~/soloist on the board (/data: kept across A/B
# updates). The running service picks a new binary up within a minute; no
# sudo needed. The status page (/status) shows when the build expires.
#
# First install only: store your API key on the board (typed there, not
# shown, not in any log):
#   ssh -t petalinux@HOST 'read -rsp "API key: " K; echo; printf "%s\n" "$K" |
#       ~/soloist/soloist setup-api-key --data-dir ~/soloist/data'
set -eu

HOST=192.168.1.47
if [ "${1:-}" = --host ]; then HOST=$2; shift 2; fi
TAR=${1:?usage: $0 [--host H] soloist_release_arm32.tar.gz}

T=$(mktemp -d)
trap 'rm -rf "$T"' EXIT
tar -xzf "$TAR" -C "$T" soloist
case "$(file -b "$T/soloist")" in
*"32-bit"*ARM*) ;;
*) echo "$TAR: not the ARMv7/ARM32 build ($(file -b "$T/soloist" | cut -d, -f1-2))" >&2; exit 1 ;;
esac

ssh "petalinux@$HOST" 'mkdir -p ~/soloist/data ~/soloist/cache && chmod 700 ~/soloist/data'
scp -q "$T/soloist" "petalinux@$HOST:soloist/soloist.new"
ssh "petalinux@$HOST" 'cd ~/soloist && chmod 755 soloist.new && ./soloist.new --version && mv soloist.new soloist'
echo "Installed on $HOST: the service restarts it within a minute."
