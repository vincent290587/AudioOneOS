# Genre map

A page to choose what plays next: a map of genres where a click
adds a song and a line drawn across it adds several. They wait, free to change,
until the button puts them in Spotify's queue, on whatever device it plays. It runs from a
local file on a PC, or on the box, where it plays. Why it is the way it is: `DESIGN.md`.

    python3 pool.py              songs and tags per genre, from ListenBrainz (pool.json)
    python3 layout.py 60 --anew  places the genres so that those sharing artists touch
    python3 choose.py --covers   nine clean songs per genre and band, and their covers
    python3 build.py             index.html, with the box's last songs

To add the artists of your own liked songs (gold towns):

    python3 liked.py start CLIENT_ID, then finish 'ADDRESS'
    python3 mine.py look, like, place     then build.py

**To add a country or a festival, follow `GUIDE.md`.** Running `layout.py` again
would move every genre. Genre names and song ids are sent out, and for `mine.py`
the names of your artists, without an account. To show the last songs, write
`places.json` ({"title": "genre"}).

## On the box

The service is in the image: `project-spec/meta-user/recipes-user/genremap`
(`box/route.py` and `box/songs.py` here are links to it). It starts at boot, the
caretaker looks after it, and the library page links to it (port 8099).

The map itself holds your own artists, so it isn't in the image. It is put in
`~petalinux/genre-map/site`, which updates of the box don't touch:

    ./send.sh [HOST]       after build.py; no password, the route goes on

The tests, on the PC, are described in `DESIGN.md`.

A town is an artist. `box/songs.py` draws its song like a card from a shuffled
pack: none twice until all were heard; at a gold town from the liked songs and,
one time in four, one by the same artist not liked yet. What was heard is kept
on the box in `~/genre-map/memory.json`.
