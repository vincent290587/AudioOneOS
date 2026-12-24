# audiolib: how a click on a track starts it and builds the queue

Decision of 2026-12-22. Code: `recipes-user/audiolib/files/audiolib`
(`Library.cached/item/fetch`, `Player.ticket/play/attach_queue`, the
`/api/play` handler) and `app.js` (`play`).

## The problem

A click sends `/api/play {container, item}` (or `{search, item}`). audiolib
plays the track **and** makes the rest of the container its queue, so the
next tracks follow. The queue needs the container's full list, and the page
may hold only part of it (200 per page, "Load more"), so audiolib fetched
the whole container from the media server on every click, before starting
anything:

- an album: ~0.2 s; "All Music" (3800 items, 8 Browse calls of 500): ~16 s;
- the ZyXEL's MiniDLNA slows down sharply under concurrent requests
  (5 parallel fetches of a 10-track album: 5.2 s each);
- impatient clicks multiplied this, and each request restarted the track
  when its fetch ended, so a slow one restarted it again later (heard: a
  replay ~20 s after a double click);
- quick successive SetAVTransportURI + Play can wedge gmrender (UPnP resets
  every connection until it is killed); see "gmrender wedge" below.

## Options considered

1. **Cache listings in audiolib (chosen).** Every item seen in any listing
   is kept by id (up to 20 000); every *complete* listing (a container
   browsed in one page, a search with all results, any container fetched
   for a queue) is kept for 10 min. A click then:
   - listing cached → plays with the full queue at once (no server call);
   - not cached → plays the track at once (from the item cache, or one
     BrowseMetadata), then fetches the listing in a background thread and
     attaches it as the queue, if that track is still the one playing.
2. **Page sends the queue** (the item ids it holds). Simplest, no state on
   the board, but the queue stops where the page's loaded pages stop
   (long containers, "Load more"), and the request body grows with it.

## Trade-offs of option 1

- **Stale for up to 10 min**: a track added to or removed from the media
  server meanwhile isn't in / is still in the queue. A removed one fails to
  play; the queue then moves on at the next track-end. Acceptable for a
  home library that changes rarely; LIST_TTL can be lowered.
- **Queue arrives late for big uncached containers** (~16 s for All Music).
  Until then the queue is that one track: "next" does nothing, and if the
  track ended first, the queue is still attached and playback continues
  with the next track (attach_queue restores the position).
- **Memory**: items are ~1-2 KB each with their DIDL; 20 000 → up to
  ~30 MB worst case, typically far less (the board has ~800 MB free).
- **More state in audiolib** (two caches, a background thread per click on
  an uncached container) instead of none.
- Not affected: radio (no listing), the browse pages themselves (still
  fetched live, they just fill the caches).

## Impatient clicks (both sides)

- Page: while a play request is pending, further clicks on tracks are
  ignored (cursor "progress").
- audiolib: each `/api/play` takes a ticket on arrival; only the newest
  ticket may start a track (older ones answer `started: false`), and the
  track that started less than 5 s ago isn't restarted by a repeat.

Tested on the board (test copy on port 8081): All Music track starts in
0.06 s, queue (3800, right position) attached 17 s later; browsed album
0.05 s with the full queue; 5 concurrent clicks: one start.

## gmrender wedge (open): the output stalls, gmrender waits forever

2026-12-22 09:10:27 (board time): a plain track change (*Hey Now* playing,
*The Hunt* requested) opened a new S/PDIF stream; within 4 s its hardware
pointer stopped (audiohub: "upnp stopped" 09:10:31, it watches hw_ptr).
gmrender then never answered UPnP again (connections reset, 0 % CPU) until
`kill -9`. Same as 2026-12-21 18:04 (three quick plays of *Blackened*).

Backtrace (`tools/soak/logs/gmr-bt-2026-12-22.txt`, no symbols): the
streaming thread `aqueue:src` sits in libasound's `poll()` waiting for room
in the ALSA buffer; the other pipeline threads in g_cond_wait; ~11
gmrender / libupnp threads blocked on a lock (behind the state change that
needs the streaming thread). So gmrender isn't the cause: **the S/PDIF
output stopped consuming** (DMA not running after the restart), and ALSA's
poll has no timeout. Probably the same driver/PL fault as the 1.1-1.6 s
wire freezes of the splice (docs/soak-2026-12-21.md §3), this time
permanent.

Next: reproduce with the driver traces on (patch 0007, trace=1) and read
the formatter registers (0x43C2_0100..) with devmem while it is stuck.
Mitigations meanwhile: a watchdog in audiolib that restarts gmrender when
UPnP fails for > 15 s; init script stop with KILL after a timeout.

### Reproduced 2026-12-22 10:39 (stall_hunt.py ... burst): it is a pause

Sequential track changes 0.3-3 s apart: 150/150 fine (`logs/stall-hunt1.txt`).
Bursts of 2-4 overlapping SetAVTransportURI+Play: stalled in the first
round (`logs/stall-hunt2.txt`). At the stall:

- ALSA (card3 pcm0p): **state PAUSED**, hw_ptr 200, appl_ptr 9800 = full
  buffer (48 kHz, period 480, buffer 9600);
- formatter MM2S: DMA_EN off, XFER 0; S/PDIF TX idle;
- driver trace (cmd 1 start, 0 stop, 3 pause push, 4 pause release):
  553.798 pause, 553.800 release + stop, close (old stream);
  553.815-554.033 new stream opened, started; **554.159 pause push, 126 ms
  after its start, never released**.

So the driver and the PL did what they were told: GStreamer paused the
new stream (alsasink uses hardware pause: the formatter advertises
SNDRV_PCM_INFO_PAUSE) in the middle of a state change and the pipeline
never continued, gmrender's service lock held by the stuck action.
Last night's "splice" fits the same mechanism when the pause is released
after ~1 s: the old stream resumes with what it still had buffered, then
the new one starts.

gmrender serializes UPnP actions (service_lock); our 0001 patch moves the
pipeline PLAYING -> NULL on a URI change while playing (PLAYING -> PAUSED
is where alsasink pauses the PCM), and also changes state from the main
loop (eos_close, retry_sink, errors). Next: GST_DEBUG log of the stuck
transition (test gmrender instance), then a fix: no hardware pause for
this device (alsasink then drops+prepares instead), and/or serializing
the main-loop state changes with the UPnP ones.

### Root cause (GST_DEBUG of a test gmrender, `logs/gst-stall-2026-12-22.txt`)

Stalled after 6 bursts. Sequence:

1. A new URI while playing: gmrender (our 0001) sets the pipeline to NULL:
   PLAYING -> PAUSED -> READY -> NULL.
2. PLAYING -> PAUSED: alsasink's `pause()` calls `snd_pcm_pause(1)`
   (hardware pause, since the formatter advertises SNDRV_PCM_INFO_PAUSE).
   The buffer is full (the stream started 126 ms before).
3. alsasink's writer (ring buffer thread) is inside `gst_alsasink_write()`:
   `snd_pcm_wait()` times out every 40 ms (4 periods), `snd_pcm_writei()`
   on the paused, full, non-blocking PCM returns **-EAGAIN**, and the loop
   continues. Forever: its "already paused, bail" check only runs when
   writei returns 0 (GStreamer 1.22.12, gstalsasink.c ~1076-1093).
4. PAUSED -> READY deactivates the ring buffer and joins that thread
   (`ring_buffer_activate: signal wait`): it never returns; gmrender's
   service lock stays held, UPnP hangs.

The kernel and the PL did exactly what was asked. A GStreamer bug,
exposed by hardware pause on this device.

Fix chosen: the formatter does not advertise hardware pause (alsasink then
implements pause as drop + prepare, so a PCM is never left PAUSED under
its writer). Tested first as formatter `fix` bit 8 (patch 0007), then a
permanent driver patch. Trade-off: a user pause/resume drops what the
device holds (<= 200 ms at 44.1-48 kHz) instead of keeping it: resume
continues from GStreamer's position, a negligible skip. Alternative not
taken (yet): patch alsasink to bail on -EAGAIN while PAUSED (needs a
gst-plugins-base rebuild; would also protect other ALSA devices).

### Confirmed (2026-12-22 11:24, `tools/soak/ab_pause.sh`)

Burst hunt on a test gmrender (port 49500), same build, only the switch:

| formatter fix | result |
|---|---|
| 0 (hardware pause) | stalled at round 3 (`logs/ab-fix0.txt`) |
| 8 (no hardware pause) | 150/150 rounds, no stall (`logs/ab-fix8.txt`) |

Permanent: kernel patch 0008 (`.info` without SNDRV_PCM_INFO_PAUSE). fix=8
set live on the board until the 0008 build is installed. Still to check
with 0008: user pause/resume from a phone (should resume, <= 200 ms
skip), the end-of-track race / boundary test (the splice), the soak.

### Kernel 0008 installed (slot A, 2026-12-22 12:09)

- Burst hunt, runtime switch 0 (the fix is now in the driver): 150/150, no
  stall (`logs/ab-0008.txt`; before 0008 the same stalled at round 3).
- UPnP Pause / Play on the main gmrender: paused = PCM PREPARED (dropped),
  resumed RUNNING; two quick pause/play pairs fine. Wire trace: paused at
  Y 3.550 s, resumed at Y 3.749 s: **~0.2 s skipped** (the dropped ALSA
  buffer), after a 2 ms fragment and the TX preroll's 200 ms of silence.
  gmrender's RelTime after resume reads ~2 s ahead (display only).

## Adding to the queue

`POST /api/queue` puts a track, a container with everything below it, or a
search at the end of the queue, or (`soon`) right after the current track;
it also removes, moves and clears. Each entry has its own `qid`, so the same
track can be in it twice. The current track always stays.

Added while nothing plays, it starts. While Spotify, AirPlay or another
UPnP controller plays, the queue waits (`pos` -1) until Play is pressed.
When another source takes over, audiohub first writes who plays now and then
stops gmrender: audiolib sees it isn't the end of a track and keeps the queue
at that track (`interrupted`).

### Undo, and who goes first

Replacing the queue (a click on another album or a station), Clear and Stop
keep the old queue for 60 s; the answer carries `undo`, a number that
`POST /api/queue {"undo": n}` takes back. Replaced: the old song goes on
where it was. Cleared: what plays now plays on. Stopped: the queue is back
but stays quiet until Play. gmrender loses a jump asked for before the new
sound has begun, and for 0.6 s still tells the time of the track before:
`_seek_soon` waits for the output to start anew.

When nothing has the output, Play starts a waiting queue before it resumes
a paused iPhone or Spotify (`queue.first` in the status). Exception: that
one was paused on the page (`held`), so Play undoes the pause. The button on
the box (K1) is unchanged: it resumes what it paused.

### Shuffle

`POST /api/queue {"shuffle": true}` puts every song that hasn't played yet in
random order after the current one; `false` sorts the queue back (`ord`) and
goes on from the current song. The queue always is in the order it plays.
With shuffle on, added songs land anywhere in what's to come, "play next"
ones right after the current song. `POST /api/play` takes `shuffle` too:
switch it on and start with any song. Undo brings back the earlier mode.

"Play all" and Shuffle start one track at once (`one_below`, about 0.2 s) and
collect the rest meanwhile; all 892 songs take under 5 s. A queue that waits
ignores what another controller plays on the box, and its end.
