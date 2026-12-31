# Genre map: guide

First how to add a country or a festival, then how the map came about: the
artists, their genres and the rivers. Why it was made so: `DESIGN.md`.

# Adding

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

For the three festivals, add the year with a question mark at the end of the line:

    # Lowlands: 2018 2025 2027?

Then `python3 build.py` and `./send.sh`. The island is empty at first. The box looks
for names on Wikipedia twice a day, adds them, and takes cancelled ones away.
"Train for 2027" on the ferry's panel puts artists you haven't heard on your
route. To hear what they play in concert these days, give the box your
setlist.fm key once: `./send.sh --key`.

**After the festival**, a week or two later, take the question mark away and get
the final line-up and what was played there:

    python3 festivals.py
    python3 setlists.py
    python3 build.py
    ./send.sh

The towns get their final places then. Didn't go after all? Take the year out of
the line.

### Any other festival

The same, with your own list of artists. To get the concert songs too, say where
it was: city, country code and month(s), as on setlist.fm:

    # Pinkpop 2019 @ Landgraaf NL 6
    The Cure; Mumford & Sons; Fleetwood Mac; Miles Kane

One still to come works too: add the names as they are announced.

Then `python3 setlists.py`, `python3 build.py`, `./send.sh`. New festivals go at the
end of the file. There are places for five harbours on the coast.

## The settlers' taste

New artists come by themselves when you star songs. How well they suit you
depends on `taste.json`: whom the listeners of your artists also love. Make it
anew when your liked songs have changed much; it asks only about artists it
doesn't know yet, and the first time takes an hour or more:

    python3 taste.py
    ./send.sh

## Spotify's addresses

After adding a country, a festival or your likes, `python3 uris.py` before
`build.py` gets the new songs' addresses on Spotify from ListenBrainz. Without it
the box has to search for them, and Spotify allows only so many searches a day.

Artists of whom few songs are known: `python3 tops.py` asks ListenBrainz for their most
played ones, `python3 tops.py 240` for four hours at most; again until nothing is left, then `build.py`. It needs
the user token of a free ListenBrainz account (their site, Settings) in `~/listenbrainz.token`.

MusicBrainz must say who an artist is, and its server is often too busy for hundreds of them (after a new festival, say).
Then take its whole list: `artist.tar.xz` from https://data.metabrainz.org/pub/musicbrainz/data/json-dumps/ (2 GB, check it
against `SHA256SUMS`), `python3 songsdb.py audioone.local` (also brings the artists of the line-ups the box found
by itself), `python3 whois.py artist.tar.xz` (3 minutes), then `tops.py`. Look at `who_found.json`, where
several have the same name, and put your choices into `HAND` in `whois.py`. The download can go afterwards.

All of them go into `songs.db`, which `send.sh` makes and sends, after fetching what the box
found by itself. How it stands: `python3 songsdb.py`. If the file is lost, `./send.sh`
gets the box's finds back from the copy there; the rest comes from the lists here.

ListenBrainz and MusicBrainz allow one call a second for all of a program together
(`collect_lib.py` here, `Web` in `living.py` on the box), and both are often overloaded.
Then the scripts here rest, 5, 10, 30, 60, 120 seconds and so on up to half an hour, and go on where they were; after some two hours
of it they save what they have, and a later run continues. The box leaves them alone for
half an hour, then longer. So give them time rather than starting them again.

The box does the same by itself, from 3 to 5 at night when nothing plays, for up to 500 artists: first those
with few songs, then the oldest addresses. For this it needs the token once: `./send.sh --key`.
What came of it: on the box, `~/genre-map/nightly.log`, every artist and every rest, also after a restart; the last
line of a night sums it up. Off: `touch ~/genre-map/nightly.off` there; on
again: delete that file. The scripts here wait during those two hours. Neither
asks again within a month what the other did: `songsdb.py` and `send.sh` tell them.

How many searches the box did, and when Spotify said no: `ssh` to it, `audiolib searches`.
Before trying things out there, `audiolib searches allow 15 60`: no more than 15 in the
next hour, for all of the box together; `audiolib searches allow` ends that.

## The voyages' crew

Who can come along on a voyage is in `crew.json`. More people, for all countries or
some that ran thin (it says which have the fewest, and which borders nobody crosses):

    python3 crew.py 3                    # three more rounds, about 10 minutes
    python3 crew.py 5 "city pop" chanson
    ./send.sh

After adding a country: `python3 crew.py 3 "the genre"`. It asks ListenBrainz, never
Spotify, and slows down when told to; if it doesn't answer, nothing is changed.

## Something else

- **Newly liked artists** (gold towns): star a song on the box, or read the
  likes again: README, "your own liked songs".
- **Is a town the wrong artist?** On islands artists are found by name. Write the
  name as Spotify does, or take it out of the list.
- **Is the page empty or broken?** Look at `index.html` before sending. On the
  box, `grep genremap: /var/log/messages` says what the service thinks.

# How the map came about

## Where the artists come from

**Discoveries (brown towns), `pool.py` and `choose.py`.** For each genre,
ListenBrainz gives up to 100 songs with that tag in each of three bands, by how
much its listeners play them:

| On the map | Band (0 is the most played) |
|---|---|
| Famous | 0 to 15 % |
| In between | 15 to 45 % |
| Hidden | 45 to 90 % |

Of these about 14,700 songs, nine per band were kept: 27 per genre, 1,345 songs by
1,254 artists. A song is kept if its tags say that it belongs (below), and:

- it has a cover, and isn't by "Various Artists";
- live versions, remixes, demos, edits and the like come last;
- an artist comes once per genre while there are enough others, and at most
  four times on the whole map.

Among those that pass, the surest come first. Nobody picked them by taste.

**Your artists (gold towns), `liked.py` and `mine.py`.** All 811 artists of your
liked songs in December 2026, the first artist of each song. 644 have a place;
for 167 no genre could be found. Those already chosen as a discovery turned gold
where they were, the others got a town of their own.

**Festivals:** everybody in Wikipedia's line-up of that year (`festivals.py`).

## How an artist gets a genre

Genres are tags that people gave on MusicBrainz, with votes, to a song, its
album and its artist. No computer listened to the music.

**Discoveries.** Only tags that are countries of the map count. The genre must
have at least a third of the votes of the artist's strongest one, and mustn't be
missing on the album, unless the song itself is clearly tagged with it. Then the song gets points for its rank and
share of votes: song and artist count 3 each, album 2. Under 1.4 it is out. This
keeps Coldplay out of Jazz, where one stray tag had put them.

**Your artists**, in this order:

1. **Their own tags** (519 artists). Tags that aren't a country help too: what
   "electropop" or "garage rock revival" stand for was learnt from the artists in
   the pool who have such a tag beside a country's, and for some common tags it
   is written down (`ALIAS` in `mine.py`). Pop, Indie rock, Alternative rock,
   Ambient and Folk count for less, so that the more precise genre wins.
2. **Who they are listened to with** (125 artists without usable tags): the genre
   most of their kin on ListenBrainz belong to.
3. Otherwise they have no town.

The highest score wins, so an artist of many styles stands in one country only.
Wrong place? Change `"g"` for the artist in `mine.json` and run `build.py`. This is
undone when `mine.py place` runs, as `country.py` does.

## Where the countries lie

Two genres are alike if they share artists: the more the same artists carry both
tags, the closer (`similar.json`). `layout.py` tried many arrangements on a
honeycomb and kept the one where most close kin are neighbours (77 %). That map
was frozen, and countries added since got a free place by hand.

Within a country, places mean nothing: towns are spread so that names have room.

## The rivers: four ways on

The red dashed lines from the end of your route (or from what plays, without a
route) are suggestions, each to one town:

| Label | Where it leads |
|---|---|
| Stay (two) | the same country; on an island the same year |
| Next door: ... (two) | two countries that touch this one, the more related ones more often; on an island other years. A country with one neighbour also gets the nearest other |

Each is an artist not heard on the box yet, of the level you chose (Famous, In
between, Hidden), by chance among the four nearest your taste (`taste.json`).
One in five is one of your own artists you haven't played on the box. When a
country has nobody left, the other levels are tried, then those not heard in the
last three days.

They stay as they are until you take one or your route ends in another place. A
click makes it the last song of the route.

The thin **blue rivers** on the land are decoration. They run downhill from a
country's hills to the nearest coast, in about half of the countries.
