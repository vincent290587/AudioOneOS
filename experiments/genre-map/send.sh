#!/bin/sh
# send.sh [HOST]: puts the built map on the box, without a password. The
# service sees the new towns.json and starts itself again; the route stays.
#
# send.sh --key [HOST]: also your setlist.fm key (~/setlistfm.key), so that the
# festival training can ask what an artist plays live these days, and your
# ListenBrainz token (~/listenbrainz.token), so that the box can fill its songs at night.
set -e
cd "$(dirname "$0")"
[ "$1" = --key ] && { withkey=1; shift; }
host=petalinux@${1:-audioone.local}
ssh="ssh -o HostKeyAlias=192.168.1.47"
$ssh "$host" 'mkdir -p ~/genre-map/site'
python3 songsdb.py "${host#*@}"      # what the box found comes home first
rsync -a --delete -e "$ssh" covers "$host:genre-map/site/"
rsync -a -e "$ssh" index.html coming.json songs.db $(ls taste.json crew.json 2>/dev/null) "$host:genre-map/site/"
[ -z "$withkey" ] || rsync -a --chmod=600 -e "$ssh" ~/setlistfm.key "$host:genre-map/setlistfm.key"
[ -z "$withkey" ] || [ ! -f ~/listenbrainz.token ] || rsync -a --chmod=600 -e "$ssh" ~/listenbrainz.token "$host:genre-map/listenbrainz.token"
touch towns.json       # the service starts again when this one changes
rsync -a -e "$ssh" towns.json "$host:genre-map/site/"
