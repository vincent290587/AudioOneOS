# Genre map

A mock-up of a page to choose what plays next: a map of genres where a click
adds a song and a line drawn across it becomes the queue. It runs from a
local file on a PC and isn't part of the image.

    python3 pool.py              songs and tags per genre, from ListenBrainz (pool.json)
    python3 layout.py 60         places the genres so that those sharing artists touch
    python3 choose.py --covers   nine clean songs per genre and band, and their covers
    python3 build.py             index.html, with the box's last songs

`layout.json` is the map as it is known: running `layout.py` again moves the
genres. Only genre names and song ids are sent out. To show the last
songs, write `places.json` ({"title": "genre"}).
