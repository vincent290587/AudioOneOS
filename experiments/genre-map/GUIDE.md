# Adding to the genre map

Everything happens on the PC, in this folder (`experiments/genre-map`), with the
box on: `build.py` asks it for the last songs. Nothing changes on the box before
`./send.sh`. If you'd rather not do it by hand, give Claude this file.

Some files are only on this PC, because they are private or big: `pool.json`,
`liked.json`, `mine*.json`, `lineups.json`, `setlists.json`, `festivals.txt`,
`covers/`. Keep a copy: they aren't on GitHub.

## A country (a new genre)

1. **Look it up**, by its name on MusicBrainz, in lower case:

       python3 country.py krautrock

   It says how many songs there are, which genres are closest, and lists the free
   places, best first:

       0.0   4.33   beside blues, progressive rock (0.12)

   Too few songs, or odd neighbours? Then it is probably no genre of its own.
   Nothing on the map has changed yet.

2. **Put it there**, with the two numbers of the place (about two minutes):

       python3 country.py krautrock 0 4.33

   With `alt` at the end it belongs to the Alternative continent. It chooses 27
   songs, gets their covers, moves those of your own artists that fit it better,
   and builds the map.

3. **Look at it**: open `index.html` in a browser. The first line printed after
   "chosen" has the artists: do they belong there? Other countries stay; only
   towns near the new border move a little.

4. **Send it**: `./send.sh`. The open page reloads itself, the route goes on.

5. **Keep it**: commit `layout.json`, `songs.json` and `similar.json`.

Not happy? Before step 5: `git checkout layout.json songs.json similar.json`,
then `python3 mine.py place` and `python3 build.py`.

There is room for about 15 more countries.

## A festival

Festivals are in `festivals.txt`. A festival is an archipelago, a year an island.

### Another year of Down The Rabbit Hole, Lowlands or Rock en Seine

1. Add the year **at the end** of the festival's line, whatever year it is: that
   way the other islands stay where they are.

       # Lowlands: 2018 2025 2019

2. Get the line-ups and what was played, build, look, send:

       python3 festivals.py
       python3 setlists.py
       python3 build.py
       ./send.sh

`festivals.py` prints every year it found. `setlists.py` needs your setlist.fm
key in `~/setlistfm.key`; without it, skip that step and the island plays any
songs of its artists.

### A festival still to come

Its line-up may be on Wikipedia already: try the steps above. If `build.py` says
there is no line-up, write the artists yourself, on lines of their own or with
semicolons between them:

    # Lowlands 2027
    Foals; Fontaines D.C.; Wet Leg
    IDLES

Then `python3 build.py` and `./send.sh`. Add names as they are announced; the
island grows, so its towns move.

**After the festival**, a week or two later: `python3 setlists.py`, `build.py`,
`./send.sh`, and the towns play what was played there. Once Wikipedia has the full
list you can replace your lines by the year on the festival's own line.

### Any other festival

The same, with your own list of artists. To get the concert songs too, say where
it was: city, country code and month(s), as on setlist.fm:

    # Pinkpop 2019 @ Landgraaf NL 6
    The Cure; Mumford & Sons; Fleetwood Mac; Miles Kane

Then `python3 setlists.py`, `python3 build.py`, `./send.sh`. New festivals go at the
end of the file. There are places for five harbours on the coast.

## Something else

- **Newly liked artists** (gold towns): star a song on the box, or read the
  likes again: README, "your own liked songs".
- **Is a town the wrong artist?** On islands artists are found by name. Write the
  name as Spotify does, or take it out of the list.
- **Is the page empty or broken?** Look at `index.html` before sending. On the
  box, `grep genremap: /var/log/messages` says what the service thinks.
