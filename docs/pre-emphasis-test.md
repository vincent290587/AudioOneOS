# Test: does the M-DAC correct CD pre-emphasis?

To do in the week of 28 December 2026, once the M-DAC is back. Takes 5 minutes.

Some old CDs were recorded with the treble boosted, and carry a flag that tells
the player to undo it. AudioOne sees the flag and says so on the CD page, but
neither corrects the sound nor passes the flag on. This test decides who should.

## Before

- Connect the M-DAC to the box's S/PDIF output (coax) and select that input.
- Stop all music on the box. The program refuses to start while something plays.
- The CD isn't needed, and is no use here: when the box plays a CD, it doesn't
  send the flag.

## The test

On the PC, in one line. It plays the same music three times, 30 seconds each:

    ssh -t -o HostKeyAlias=192.168.1.47 petalinux@192.168.1.33 'cd ~/emphasis; python3 emphasis-test.py 1-music-plain.wav off; python3 emphasis-test.py 2-music-boosted-flag.wav off; python3 emphasis-test.py 2-music-boosted-flag.wav on'

| Piece | What is sent | What to hear |
|---|---|---|
| 1 | normal recording | the reference |
| 2 | boosted recording, without the flag | clearly brighter, mostly the hi-hat |
| 3 | the same boosted recording, with the flag | like 1: the M-DAC corrects it; like 2: it doesn't |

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
- The two files: from the test CD's folder on the PC,
  `~/Downloads/pre-emphasis-test-cd/` (its `make.py` makes them again).

## Known already (27 December 2026)

- The test CD is read exactly (7,938,000 samples the same as its files), and the
  flag is found on tracks 2, 4 and 6 only, as made.
- The flag reaches the output: the monitor read channel status `0c 00 00 00 02`
  with it and `04 00 00 00 02` without, tried with silence.
- A first simple correction brought track 2 within 0.5 dB of track 1 up to 10 kHz
  and 1 dB at the top; a better filter is needed if the box is to do it.
