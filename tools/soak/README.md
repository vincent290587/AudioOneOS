# Playback soak and diagnosis scripts (2026-12-21/22)

Findings: `docs/soak-2026-12-21.md`. Run from the PC; the board is
192.168.1.47, the library the ZyXEL MiniDLNA (192.168.1.1:8200).

- `shuffle_soak.py HOURS LOG`: random album, random track, let the queue
  roll, jump; logs spdifmon verdicts and integrity counters.
- `interrupt.py MINUTES`: interrupt a playing track with a short one; verdicts.
- `boundary.py MINUTES`: play a track right at another's natural end
  (the race); stops at the first mismatch. Needs `short_alb.json`
  (short lossless tracks with their album ids; see the notes).
- `replay.py`: replay given tracks from idle.
- `trackhash.py`: spdifmon's hash (fmix32 sum over non-zero samples) with
  prefix sums, in numpy (use /usr/bin/python3).
- `dlna.py OID`: DLNA object id → file URL.
- `analyze.py SAMPLES Y_OID T_START T_END [OTHER...]`: explain a mismatch
  from sampled spdif_mon counters (board loop: `sudo devmem 0x43C90010 64`,
  `0x43C90018 64`, `0x43C90010 64`, one line "t acc nz acc2").
- `race.py` (test gmrender into hw:Loopback,0,7 + arecord), `race_real.py`
  (main gmrender, port 49494), `race_tr.py` (test gmrender on the real
  output): play X, then X+1 when X stops, then Y after DELAY.
- `capmap.py RAW OID...`: map a loopback capture onto source tracks.
- `tctl.py PORT play OID | stop`: minimal AVTransport control.

The board-side samplers (/tmp/sampler.sh etc.) are in the notes. Each
`sudo devmem` is logged to syslog.
