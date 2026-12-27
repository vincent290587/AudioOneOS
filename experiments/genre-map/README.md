# Genre map

A page to choose what plays next: a map of genres where a click
adds a song and a line drawn across it becomes the queue. It runs from a
local file on a PC and isn't part of the image. Why it is the way it is: `DESIGN.md`.

    python3 pool.py              songs and tags per genre, from ListenBrainz (pool.json)
    python3 layout.py 60 --anew  places the genres so that those sharing artists touch
    python3 choose.py --covers   nine clean songs per genre and band, and their covers
    python3 build.py             index.html, with the box's last songs

To add the artists of your own liked songs (gold towns):

    python3 liked.py start CLIENT_ID, then finish 'ADDRESS'
    python3 mine.py look, like, place     then build.py

`layout.json` is the map as it is known: running `layout.py` again moves the
genres. To add one, give it a free cell there (x, y, next number, colour), then
`pool.py GENRE`, `choose.py --keep --covers`. Genre names and song ids are
sent out, and for `mine.py` the names of your artists, without an account. To show the last
songs, write `places.json` ({"title": "genre"}).

For festivals, write `festivals.txt` with a line for each, "# Lowlands: 2018
2025" on one line, then `festivals.py` once, `setlists.py` for
what was played there (needs a setlist.fm key), and `build.py`. A festival it doesn't
know is written out as in `festivals.example.txt`. To try a list without touching
the map: `build.py LIST FOLDER`.

## Playing on the box (trial)

`box/route.py` runs on the box from `/tmp` (gone after a reboot), serves the
map on port 8099 and plays the route: it hands Spotify one song at a time,
30 s before the current one ends. The page is live when it comes from there,
a mock-up when opened as a file.

    rsync -a index.html towns.json box/route.py box/songs.py covers petalinux@BOX:/tmp/genre-map/
    ssh petalinux@BOX 'cd /tmp/genre-map; setsid nohup nice python3 route.py . 8099 >route.log 2>&1 </dev/null &'

The tests, on the PC, are described in `DESIGN.md`.

A town is an artist. `box/songs.py` draws its song like a card from a shuffled
pack: none twice until all were heard; at a gold town from the liked songs and,
one time in four, one by the same artist not liked yet. What was heard is kept
on the box in `~/genre-map/memory.json`.
