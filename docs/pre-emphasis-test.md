# Test: does the M-DAC correct CD pre-emphasis?

**Done on 30 December 2026: the M-DAC corrects it.** With the flag, the boosted
noise sounded like the normal one. So the box should pass the flag on, and never
correct the sound itself. Another DAC needs its own test, which takes 5 minutes.

How the flag gets there: `audiolib` gives tracks with pre-emphasis a stream of their
own, named `….emphasis.wav`. `gmrender` sees the name and writes its process ID to
`/sys/module/snd_soc_xlnx_formatter_pcm/parameters/emphasis` (gmrender patch 0004).
The audio driver announces it for that process only, at 44.1 kHz (kernel patch 0014).
Where flagged and normal tracks meet, playback restarts: a short pause.

Some old CDs were recorded with the treble boosted, and carry a flag that tells
the player to undo it. AudioOne sees the flag and says so on the CD page, but
at the time of this test neither corrected the sound nor passed the flag on. The
test decided who should.

## Before

- Connect the M-DAC to the box's S/PDIF output (coax) and select that input.
- Stop all music on the box. The program refuses to start while something plays.
- The CD isn't needed.

## The test

Turn the volume down first: noise is loud. On the PC, in one line. It plays three
pieces of rushing noise, 8 seconds each:

    ssh -t petalinux@192.168.1.47 'cd ~/emphasis; python3 emphasis-test.py noise-plain.wav off; python3 emphasis-test.py noise-boosted.wav off; python3 emphasis-test.py noise-boosted.wav on'

| Piece | What is sent | What to hear |
|---|---|---|
| 1 | normal noise | the reference, "shhh" |
| 2 | boosted noise, without the flag | clearly sharper, "sss" |
| 3 | the same boosted noise, with the flag | like 1: the DAC corrects it; like 2: it doesn't |

Music doesn't work for this: with the test CD's music all three pieces sounded the
same, because only a quiet hi-hat lies high enough to be boosted.

The program prints "announced: pre-emphasis" for piece 3 only. Pieces 2 and 3 are
the same samples, so a difference between them comes from the DAC. In doubt, play
one of them again: the part between the quotes, with only that command.

## After

- **It corrects**: pass the flag on for the tracks that have it. That is a change to
  the audio driver (channel status, kernel patch 0006). The sound stays bit-perfect.
- **It doesn't**: correct those tracks in `audiocd`, in 24 bits, and say so on the
  page. They are then no longer bit-perfect; other tracks are untouched.
- Never both: the treble would be cut twice.

## If something is missing

- The program: `tools/emphasis-test.py`. It goes to `~/emphasis/` on the box.
- The two files: 8 seconds each of `5-noise-plain.wav` and `6-noise-boosted-flag.wav`
  from the test CD's folder on the PC, `~/Downloads/pre-emphasis-test-cd/` (its
  `make.py` makes them again).

## Known already (27 December 2026)

- The test CD is read exactly (7,938,000 samples the same as its files), and the
  flag is found on tracks 2, 4 and 6 only, as made.
- The flag reaches the output: the monitor read channel status `0c 00 00 00 02`
  with it and `04 00 00 00 02` without, tried with silence.
- A first simple correction brought track 2 within 0.5 dB of track 1 up to 10 kHz
  and 1 dB at the top; a better filter is needed if the box is to do it.
