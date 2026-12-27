#!/bin/sh
# send.sh [HOST]: puts the built map on the box, without a password. The
# service sees the new towns.json and starts itself again; the route stays.
set -e
cd "$(dirname "$0")"
host=petalinux@${1:-audioone.local}
ssh="ssh -o HostKeyAlias=192.168.1.47"
$ssh "$host" 'mkdir -p ~/genre-map/site'
rsync -a --delete -e "$ssh" covers "$host:genre-map/site/"
rsync -a -e "$ssh" index.html $(ls taste.json 2>/dev/null) "$host:genre-map/site/"
rsync -a -e "$ssh" towns.json "$host:genre-map/site/"
