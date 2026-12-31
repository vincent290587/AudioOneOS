# Genre map: design and decisions

State of 27 December 2026. How to build and run it is in `README.md`; this is
why it is the way it is. A decision marked (user) was asked for or confirmed by
the user, the others are choices that can be changed.

## What it is for

A visual way to choose what plays next, by genre, seen on a PC and mainly for
discoveries (user). A click adds one song, a line drawn over the map
several; a button puts them in Spotify's queue. It isn't a background picture: that idea ("Landscape") is parked in
`../landscape`.

## The parts

| Part | Where | What it does |
|---|---|---|
| Collecting | `collect_lib.py`, `pool.py`, `layout.py`, `choose.py`, `liked.py`, `mine.py` | songs per genre, the places, the user's own artists. Run by hand on the PC, rarely |
| Building | `build.py` | puts it all into one `index.html`, and `towns.json` for the box |
| The page | `page.html` | map, drawing, picking the towns of a line |
| The service | `box/route.py` | keeps the staging area, finds songs, commits them to Spotify's queue |
| Songs | `songsdb.py`, `box/shelf.py`, `box/nightly.py` | all known Spotify addresses: `songs.db` from the PC, `finds.db` from the box |
| Voyages | `crew.py`, `box/voyage.py` | who can come along (PC); the course and its artists (box) |
| The draw | `box/songs.py` | which song a town plays, and what was heard |

The service holds the truth. Pages ask for the state every 1.5 s and send the
whole route when it is changed, so several can be open.

## The map

- **Genres that share artists touch.** Likeness comes from the tags of the
  artists on ListenBrainz; `layout.py` looks for the best places on a
  honeycomb. 77 % of the close kinships are neighbours; free placement by
  forces gave 57 %.
- **Nothing moves any more.** `layout.json` is frozen: people remember places.
  A new genre gets a free cell by hand.
- **Alternative is a continent** (user) of 18 countries, with a dark red border.
- **49 genres**; Psychedelic and Garage rock added, Math rock removed (user).
- **The look is a political wall map** (user): flat colours, a deeper band along
  borders, serif names. The land is drawn by a shader, and `where()` in the
  page must give the same coast: change both or neither.
- **A town is an artist** (user), not a song. Gold: an artist of the user's
  liked songs. Brown: a discovery.
- **Covers only for the songs of the route** (user). Every town got one when
  zooming in at first; it cluttered the view. Zooming in now shows more names.
- **Famous / In between / Hidden** choose which discoveries are shown, by
  how much they are listened to.

## Unexplored land, gold, expeditions (user)

- **Land is pale until heard.** Every artist heard lets the colour in around
  their towns, on the mainland and the islands alike. It isn't per country: a
  spot shows where one has been. Heard means a song of theirs began on the box
  since the memory was started (26 December 2026), also from Spotify's app;
  liked artists aren't counted as heard. The hint of a country says how many.
- **Gold rush.** The star beside the playing song is the box's own star
  (`/api/star`), so it also lands in the box's list and its Spotify playlist.
  Any starred song on the box turns its artist's town gold, and joins the liked
  songs that town draws from. Likes given in Spotify's app aren't seen: the
  box's Spotify link has no permission to read them.
- **Expeditions** keep the towns of a route, played ones included, not the
  songs: travelling one again draws others. It is added to the route like a
  line. Kept on the box in `~/genre-map/expeditions.json`.

## Voyages (user): from one country to another with artists you don't know

- **As explorative as possible** (user): nobody who is on the map, is liked, or was ever
  heard here. Your taste only tips the scales, by a third at most. Famous / In between /
  Hidden says how well known the strangers are (user), by their listeners on
  ListenBrainz; if a country has nobody left at that level, the nearest one helps out. A
  country where no stranger is left (City pop: few songs have an address) lends discoveries
  of the map that were never heard.
- **It is planned in the Expeditions panel** (user: extra care for where it goes): a voyage is an
  expedition the box thinks up, and saving routes stays where it was. On a PC the map
  makes room, so that no country lies under the panel. On a phone it has a button,
  Trip, and the sheet shrinks once there is a course to look at.
- **You choose on the map**: while From or To waits, a click on a country fills it, and
  adds nothing. A cross as on a pirate's treasure map marks both (user). "Unknown
  destination" takes a country you have heard little of, at least two borders away.
- **A slightly winding course** (user): through countries that touch, rather related
  ones, by chance not always the same, with a detour of two countries at most through one rarely
  visited. As many countries as 45 % of the songs allow, so that each has a few.
- **The crossing is carried by somebody who belongs to both countries**, by their
  listeners' tags: Bibio between downtempo and ambient. Within a country, who leans back comes
  first and who leans on comes last. We know nothing of tempo or mood.
- **45 minutes, 90 or 3 hours are 10, 20 or 40 songs.** Twenty can be added without being
  asked again.
- **Nothing changes until "Put on the route"**, and that is only the staging area.
  Before, one artist, one country or the whole course can be drawn anew; who was
  turned down doesn't come back in this course. Meanwhile other towns, suggestions and the route
  step back, and the course is dotted and dark: grey is staged, red is queued.
- **They have a town while they are on the route.** Listened to for 30 seconds they keep it, else it goes,
  and they aren't asked along again. Taken off unheard, they may come another
  time. The page that charted the course chose the spots and the box keeps them, so every page
  shows the same. A saved voyage brings its artists back.
- **No searches**: `crew.py` gets songs and Spotify addresses from ListenBrainz beforehand.
  Who has none isn't in the crew. `crew.json` says nothing about the listener; the box
  leaves out whom you know (`voyage.py`). Its towns are in `~/genre-map/voyages.json`.

## Settlers (user): the map grows

- **A star brings up to three new artists**, about one a day, seven a week at most
  (user). A star that hasn't brought anybody yet goes first, the same day.
- **Who comes**: of the hundred artists whom the star's listeners also love
  (ListenBrainz), those not on the mainland. Four things count: how close they
  are to the star, how many of your own artists they are close to (`taste.py`),
  whether their genre is near the star's, and how famous they are: at 12,000
  listeners the chance is halved. Without the last two, King Crimson brought
  Gorillaz and James Blake brought Beyoncé. Among the best four it is chance.
- **Where**: the country their tags say (as in `GUIDE.md`), else the star's. The
  roomiest spot; nobody moves. The page finds it from the order they came in,
  so every page finds the same.
- **A red ring** until they were heard; the hint says for whom they came. They
  open with the song Spotify lists first, and count as discoveries.
- **Three skips in a row** (under 30 s) and they leave for good, unless starred.
- All this happens on the box (`living.py`), which sends artists' names and ids
  to ListenBrainz and MusicBrainz, nothing about the listener. Kept in
  `~/genre-map/settlers.json`. An artist who is on a newly built map is no longer
  a settler.

## From a line to towns

- One song per 52 units of line in a country: 3 to 5 through the middle, 1 or 2
  over a corner, up to 20 when wandering (user). On an island one per 26.
- Slips over a ragged border of less than 14 units don't count.
- At each point, one of the four nearest towns, the nearer the likelier (weight
  exp(-distance / 22)). Gold towns count as 34 units further, because the map is
  for discoveries; artists heard in the last 3 days as 70 further.
- An artist comes once per line, even with several towns.
- A click on an artist or a country adds a song at the end of the route (user),
  as a line does. On a phone the card can also put it first.
- A click on a song staged takes it off (user), on the map as in the bar,
  with Undo.
- **Two to stay, two next door** (user): the dotted lines' suggestions. There was a
  third kind, "Far away": pure chance, a line across the whole map, and never in
  view when zoomed in. Until then all of them were chance; now they go by taste
  and by what was heard (details in `GUIDE.md`), and don't change under your eyes.
- A new line is added to the route, it doesn't replace it (user).
- **The harbours say what lies over the water** (user): how many songs of that
  festival are queued or still to add, and a red ring when the music is there.

## From a town to a song

Like a card from a shuffled pack, chance without repeats (user):

1. A discovery opens with the map's song: it was chosen as an introduction.
2. A gold town opens with a liked song. After that, one time in four (`NEW`) it
   is one by the artist that isn't liked yet.
3. No song comes back until all the box knows were heard. Then the pack is
   shuffled, but the last third heard rests.
4. The song is drawn when the town is added or hovered over, and stays until it
   was heard: what the page shows is what plays.
5. If Spotify doesn't have a song, another by the same artist takes its place.
   Grey only means: nothing by this artist.

An artist's towns (at home, on an island, on two genres' land) share one memory
and never have the same song waiting. Songs count as the same across editions
("- 2011 Remaster", "(Live)"), but "Part Two" isn't "Part One". Artists count as
the same however written: `key()` in `songs.py`, `plain()` in the page.

## Playing

- **Staging, then commit** (user). Songs chosen on the map wait in a staging
  area: a broken line, free to add to, take from, clear and undo. One button
  puts them all at the tail of Spotify's queue: a whole line. Red
  is settled, grey and broken is still open (user); the bar and the phone's list
  name the two parts. What is chosen after that is staged again, and the next commit goes to the tail
  again. Nothing reaches Spotify without the button.
- **On whatever device Spotify plays** (user). The box's client controls the
  account's active device, so the map works for a laptop or a phone as well.
- **The button says what it does.** "Add 6 to the queue" while Spotify plays
  anywhere; "Play 6 on the box" while it doesn't: the first song starts there,
  the others go to the queue, and a station ends. With queued songs waiting and
  nothing staged it is "Play on the box", and just goes on.
- **No Next, no taking back.** Spotify's client can add to its queue but not
  remove, so skipping and removing committed songs is done in the Spotify app.
  More than twenty songs ask once more for that reason.
- **Before 28 December 2026** the service handed over one song at a time, 30 s
  before the end of the current one, so that all could still be changed. It
  only did so when the box itself played, which made the map useless for music
  elsewhere.
- **It says "ok" to anything**, so the service looks in the queue whether the
  songs have arrived; twelve take about six seconds to show. One that didn't
  gives way to another by the same artist, in staging. If Spotify fails halfway,
  the rest stays in staging: nothing lost, nothing twice. Missing songs (grey)
  stay too.
- **The button doesn't wait** (user). It counts all songs at once and can be
  pressed at once; the box goes on looking while it adds, in the route's order.
  Songs with a known address are ready immediately, the others are looked for
  three at a time: the same number of searches, sooner.
- **The queue is followed, not owned.** Committed songs leave the map's line as
  they begin, and also when they were cleared or skipped in Spotify's app (seen
  within about half a minute). The client shows no more than 80 songs of the queue,
  and for two seconds after each song change only ten. When songs of the playlist
  follow it is the whole queue; else nothing is concluded about the tail,
  unless it stays away for 40 seconds. Spotify itself takes more (85 on top
  of 15 was fine).
- **What is behind us** follows from the song that plays, once per song: the
  same one may be in the queue again. If Spotify still has the songs before
  it, it was started by hand, and the queue stays as it is.
- **A commit survives a crash.** Before the first song goes, the service writes
  down which ones it is about to send. Started again in the middle, it first
  looks for 9 seconds at what did arrive: those are queued, the rest is
  back in staging. Nothing is sent twice.
- **Spotify may play another edition**, with its own address: songs are also
  recognised by title and artist, and else by having left the queue.
- **Pages can be a moment behind.** They send the state they last saw; what
  was committed or began since isn't added again.
- **A mast starts its station** (user), through the box's own library page. The
  box pauses Spotify for it, the marker goes to the mast, and Spotify's queue
  waits; "Play on the box" goes on with it and ends the station. Radio songs don't colour the land.
- **As few searches as possible.** Spotify allows an account a number of searches a
  day (it doesn't say how many) and then none for hours: on 27 December 2026 the
  route stood still for it. So `uris.py` gets the songs' addresses from
  ListenBrainz beforehand, for nine in ten artists of the mainland; pointing at a
  town never searches; and when Spotify says to wait, the box does, finds
  the songs it has addresses for, and keeps the others in staging. Adding to the
  queue doesn't count as a search.
- **Nothing is searched twice.** `songs.db` has all songs whose address is known, some
  7,000 artists, on the map or not. Two files, each with one writer (user: "who updates it?"): the PC
  writes `songs.db`, the box only `finds.db`, what it had to search for since the last map.
  `send.sh` brings the finds home first, and the box drops those that the new `songs.db`
  has. So either can be away or lost for months. The box's word counts over ListenBrainz's; "not on
  Spotify" holds for 30 days. Every address has the date it was filled in and by whom. Nothing in it says what was heard or liked. (`towns.json` still has
  songs too, for a box with an older service.)
- **The box fills its songs at night** (user; `nightly.py`). From 3 to 5, when nothing plays
  from any source and hasn't for ten minutes, it asks ListenBrainz about artists with fewer than three songs,
  then about those asked or filled in longest ago, more than 90 days. 500 artists at most.
  One question at a time, with the PC's rests when they are busy, and while MusicBrainz rests it goes on with the
  artists it needn't ask there, trying MusicBrainz every half hour at least until five; music ends it at once.
  `songs.db` tells it whom the PC asked already and who they are (`asked`), and the PC hears the same
  from it: in the first night 104 of 111 had been asked before, in vain. The PC's
  collectors keep out of those hours, for the two count as one there. It writes only
  `finds.db`, as "nightly": that counts over the PC's lists, but never over what a search on
  Spotify gave. An address stays as long as ListenBrainz still names it for the song.
- **Who an artist is, from MusicBrainz' own list** (user; `whois.py`). On 30 December 2026 its server
  answered 9 questions in 90 minutes. In the list, 391 of 525 were clear. Of several with the same name only one that is listened to ten
  times as much as the next is taken, or one chosen by hand: a wrong artist is worse than none.
  The box's own line-ups count too (`guests.json`): on 31 December 2026 all 33 artists its night couldn't ask about were theirs.
- **An address that doesn't play** (`dead` in `finds.db`). Spotify's client says "ok" to it; in the
  queue it never appears, and as the first song it makes everything silent (tried on
  29 December 2026). If other songs of the same commit did arrive or play, it is never used again.
  Else it may be the network: after one time the song rests for a day, after a second it is
  given up; three silent ones in a row blame nobody. When the first is dead the next one
  starts. A song Spotify passes over after the last one played to its end
  counts as one time. The song itself isn't lost: another address, from the night's
  questions, which begin with these, brings it back; and an address that plays is cleared.
- **One count for the whole box.** The quota is the developer account's, for all its
  programs, so `audiolib` (starred songs) and this service count in one file,
  `searches.json` beside the login, which outlives a restart. When Spotify says no after a
  whole day of counting, the number tells the limit. Settlers, whom nobody waits
  for, get 40 a day, and none once half of the known limit is used. A search for one
  that breaks off goes on where it was. A second page of an artist's songs
  is fetched only if the first has fewer than six.
- **Two ways to an artist's songs.** The search for songs drowns short names in
  longer ones (Arca in Arcane), so if it gives nothing, the artist is
  searched by name, allowing a small difference in spelling for names of 8 letters or more, and a song in
  turn comes from each of four albums. Who isn't on Spotify stays grey, and is
  tried again when the service starts.
- **Failures**: a commit without an answer says so on the page, and is up to you
  to repeat. A search Spotify refuses is put aside and the next
  song is looked for.

## On the box

- **The program is in the image, the map isn't** (user: permanent). The map holds
  the listener's artists, and changes more often than the software: it lies in
  `~petalinux/genre-map/site`, beside the memory, the expeditions and the route,
  on the data partition that updates keep.
- **A new map needs no password.** The service sees a new, whole `towns.json`
  and starts itself again in the same process.
- It runs as `petalinux`, like Spotify's client, and below the player's
  priority. The caretaker restarts it, but never reboots the box for it.

## On a phone (user)

- **The PC keeps its page** (user); a phone gets its own controls on the same map,
  in the same file: `PHONE` is true for a small screen used by finger, or with
  `?phone` in the address, to try it on a PC.
- **One finger moves the map, two zoom.** Before, moving drew a route: 200 songs in
  one evening. Drawing has a button, for one line at a time.
- **A tap shows a card** and its buttons (add to the route, put it first, take it off,
  listen, surprise me), since there is no pointing without touching. It takes
  the nearest town within a finger's width.
- **A tap on the map only does that.** The card that opens, or the message that
  moves out of its way, can come under the finger: for a third of a second it
  takes no presses, else it pressed Undo unasked.
- **The route is a list** under "6 to add, 3 in the queue"; a tap on one goes to its town.
  Famous / In between / Hidden and the expeditions are under More.
- It starts at the size a PC shows the whole map, around the song that plays.

## Safety and privacy

- Only on the home network. The service answers to the box's address and local
  names, and takes only JSON, so that other web sites can't use it.
- Titles come from outside and are never put into the page as code (tested).
- `setlists.py` needs the user's own setlist.fm key (`~/setlistfm.key`, free for
  non-commercial use). Neither key nor lists are in git; the page links to the
  site.
- Out of git: listening history (`liked.json`, `mine.json`, `places.json`),
  `festivals.txt`, and the covers, which aren't ours.
- What was heard stays on the box: `~/genre-map/memory.json`. `kin.json`, `near.json`
  and `taste.json` (who is near your artists) are out of git too. Files are written
  whole or not at all.

## Tests

    cd box; python3 -B -m unittest test_route test_review test_living test_voyage test_shelf test_calm test_evenings
    cd tests; for i in 1 2 3 4; do node test_page.mjs $i/4 & done; wait

- `test_route.py`, `test_review.py`: the rules above, one by one.
- `test_evenings.py`: whole evenings against a pretend Spotify that loses the
  network, renames songs and doesn't have others, with a listener who draws,
  clears, commits, skips and pauses at random, some with crashes in the middle of
  a commit. `python3 test_evenings.py 100 1` runs more.
- `test_page.mjs`: the real page and service in Chrome, with a pretend Spotify.

Neither replaces the real thing: the pretend Spotify only has the quirks we
know. `tests/board/map-check.py` drives the map on the box with the real
Spotify: order, song changes, pressing twice, pause, station, a service or
client killed during a commit, 85 songs at once. It plays music and fills
the queue, which afterwards has to be skipped empty (part `away`).

## Festivals: archipelagos and ferries (user)

- **One archipelago per festival, one island per year the user was there.** Each
  has a chart of its own, reached by ferry from a harbour on the mainland's
  coast. Twelve islands around the mainland were tried first: they looked like
  genres and used up the sea.
- **All charts lie on one plane**, 10000 units apart, so a town is still an x and
  a y and a route can cross the water. A line is drawn in one chart; the route
  goes on over the harbours.
- **An island's size follows its line-up**, so towns are equally dense
  everywhere. A line gives as many songs as in a country, whatever the size.
- **Three islands in a row, by year.** A later year comes at the end and moves
  nothing; the charts before it stay as they are.
- **An artist has a town on every island they played**, and at home. Pointing at
  one shows the others. All share one memory, and wait with different songs.
- **Concert nights (user).** Where setlist.fm knows what an artist played at that
  festival, their town on the island plays those songs first, by chance, and
  the hint says "Played here in 2018". After them it goes on like any town. 394
  of the 1133 towns have such a list. The lists are made by visitors: some hold
  a few songs only. Songs from tape are left out, covers are kept; what Spotify
  doesn't have gives way to another (39 of 40 in a sample were there).
- Gold means the same as everywhere: an artist of the user's liked songs.
- `festivals.txt` (out of git) says which festivals and years; `festivals.py`
  gets the line-ups from Wikipedia (`lineups.json`): it has a list per year for
  Down The Rabbit Hole, Lowlands and Rock en Seine. Other festivals can be
  written out by hand, see `festivals.example.txt`. The lists are as complete as
  Wikipedia is, and may include comedy or talks.
- Artists that aren't on the map are looked up on Spotify by name alone, which
  can find a namesake.

## Festival training (user)

- **"2027?" in `festivals.txt` is a festival to come.** Its island is there from the
  start, sized for 150 artists, and fills as the line-up is announced.
- **The box looks itself**, twice a day, because line-ups change several times
  (user): `lineups.py` reads the festival's own programme page first (Wikipedia had
  no name for 2027 when the festivals had published 81), then the same Wikipedia
  pages as `festivals.py`. A page about another year isn't used. If one of them
  doesn't answer, names may come but none goes. A name
  that is missing twice in a row is cancelled; a page that suddenly lost a third
  of its names is taken for a page being edited.
- **A name gets a spot by itself**, not by its rank, so nobody moves when others
  come or go. An island to come has no influence on its neighbours' coasts.
- **Train** puts eight artists on the route that weren't heard here yet: two of
  your own at most, the others by taste (`taste.json`) with a little chance. It
  works for every year. Progress is the colour of the land, and the count.
- **What they play**: for a festival to come the songs an artist played most in
  the last twenty concerts, from setlist.fm ("From their concerts these days").
  That needs the user's key on the box, sent only with `send.sh --key`; without
  it, the song Spotify lists first. For past years: the concert itself.

## Known limits

- With more than 80 songs in Spotify's queue its client doesn't show the last ones. If an
  answer is lost or the service crashes while adding there, the box can't look whether that one song
  arrived: it stays in staging, and adding it again may double it.
- No pause button (user): pausing is done in Spotify's app or on the box.
- With AirPlay or a CD playing the button says "Play on the box". What it does
  then hasn't been tried.
- Paused on a laptop counts as not playing: the button then moves the music to
  the box.
- 167 liked artists have no known genre and aren't on the map. Songs liked since
  the list was made aren't gold.
- An artist is one place, though some belong in several.
- Everyone at home shares one route and one memory.
- A tablet gets the PC's page: one finger draws, two move and zoom.
- If the network to Spotify's client is away when a song begins, it isn't noted
  as heard.
