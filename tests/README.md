# Tests

- `tests/run-pc.sh [--fpga]`: the daemons' logic on the PC with a fake board
  (seconds), and with `--fpga` audio_fpga's testbenches (a few minutes).
  Run it before every commit.
- `tests/board/check.py [GROUP...]`: a running board, after every bundle
  (about 15 min). Bit-perfect playback, journeys, stress, health; `--help` lists the
  groups. It plays quiet noise and library tracks, and refuses to start while the
  box is in use.
- `tests/board/keep-soak.py`: the radio with and without Keep, in turn.
- `tests/board/check.py --soak HOURS`: overnight, before merging to
  `bitperfect`. Failures keep the board's logs and wire captures in
  `tests/board/results/`.

A mismatch, a hang or a failed recovery holds back the merge; the rest is
only logged. It is a one-box project: override when it makes sense.

## By hand, after bigger changes (about 20 min)

- [ ] iPhone AirPlay: play, pause, resume with K1, next with K1 held, cover on screen
- [ ] AirPlay takes over from the radio, and gives the output back
- [ ] Spotify app: play, then pause and run `check.py spotify`
- [ ] USB input: plays through the bypass; the screen shows the measured rate
- [ ] K1 double press stars the song; it shows on the web page and in the playlist
- [ ] Phone browser: search, play, "Load more", radio, status page
- [ ] Screen dims after 30 s, goes off after 10 min, wakes on K1
- [ ] Listen: start of a track, a rate change, a skip: no click, nothing cut

Only when boot or update code changes: the acceptance tests in
`docs/ab-update-spec.md` (6, 8, 11 and 12 were never run).

## The library page

`node tests/web/run.mjs [part of a name]` drives the page in headless Chrome
against a made-up box with slow or failing answers (`run-pc.sh` runs it too).
To try the page by hand before it is on the box: `tools/webui.py`, then
http://localhost:8090. It plays on the real box.
