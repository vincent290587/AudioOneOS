# Keeping songs from the radio

The Keep button (the arrow beside the star, and on the last few songs) stores
one song as the station sent it. Star and Keep are separate: the star writes
down a name, Keep stores the sound.

- **radiokeep** (127.0.0.1:8098) asks audiolib every 3 s which station plays,
  fetches it over a connection of its own and remembers the last 15 minutes in
  memory. Nothing is stored without a press.
- The song is cut by the times the station announces, with 5 (Radio France) or
  8 s (Radio Paradise) more at both ends. Measured:
  `experiments/radio-keep/README.md`. The file is written about 15 s after the
  end of the song, once the next one's beginning is certain.
- A song the station breaks off within 30 s for the next one is not kept; when a
  show replaces the plan, the last announced end counts.
- FIP Pop, FIP Hip-Hop and NTS don't say when songs begin: there it keeps the
  last 5, 10 or 15 minutes.
- Files: `/data/radiokeep`, listed in `index.json`. FLAC is packed anew with
  every sample the same (its frames are numbered from when the station went on
  air); AAC becomes .m4a and MP3 stays .mp3, both without encoding anew.
- 10 GB at most, and 2 GB of `/data` stay free. Full means no more is kept;
  nothing is ever deleted by itself.

## It must not touch the listening

- A process of its own at nice 15, ffmpeg at 19. If it dies, only the button
  goes away. The caretaker restarts it but never reboots for it.
- It connects 10 s after a station began, not while the player starts, and
  follows one station (one more only while a song from it is being kept).
- At most 200 MB a station (FLAC needs about 100, AAC 22). Under 200 MB of
  available memory it gives everything back.
- audiolib reads the kept files itself, so they play at normal priority, and
  it never waits for radiokeep outside of the Keep requests.
- The price: the station is fetched twice, 1 Mbit/s more for Radio Paradise.

Switch it off without a new bundle: `sudo touch /data/radiokeep/off` (takes
3 s, plus a minute to forget the station); `sudo rm` it to switch it on.
