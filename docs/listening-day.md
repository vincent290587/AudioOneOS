# Listening day: sound, the Philips TV, leftovers

For when the M-DAC is back (after Wednesday 30 December 2026). About an hour;
part 1 is the one that decides something, the rest can wait. Write results in
the tables, or just tell Claude.

The FPGA design has changed since the sound was last listened to: Bluetooth's
audio input and the nRF UART are gone, HDMI is in. The samples can be checked
without ears (Claude does that before the day, see the end). What only this day
can tell: clicks, noise or hum in the DAC or amplifier, above all with a picture
on the TV.

## 0. Set-up (5 min)

- M-DAC on the box's coax output, that input selected. **Start with a low volume.**
- HDMI cable out.
- The box runs the latest bundle: http://192.168.1.47/status opens, no red.

## 1. The sound, without and with HDMI (25 min)

**Done on 30 December 2026** (bundle 20261230143531): radio, media server and Spotify,
without and with HDMI: no click, nothing that disturbed. The monitor agrees: no
breaks, clicks or parity errors, and the five songs played to their end were
bit-perfect (two at 96 kHz, three at 44.1). Not reported: AirPlay and the paused
noise check (row 7).

Everything twice: first with the HDMI cable out, then with the TV on and showing
the box. Listen for clicks, dropouts, a missing start of a song, hiss or hum in
quiet passages.

| | What | HDMI out | HDMI on |
|---|---|---|---|
| 1 | An album you know well, 5 min | | |
| 2 | Next song, 5 times quickly | | |
| 3 | A 44.1 kHz song, then a 96 or 192 kHz one: does the M-DAC show the new rate? | | |
| 4 | FIP, then Radio Paradise, 2 min each | | |
| 5 | Spotify, 5 min, over a change of song | | |
| 6 | AirPlay from the iPhone, 2 min | | |
| 7 | Paused, volume up a little, **carefully**: silence? | | |

Turn the volume back down after 7. Then, with music and the picture on:

| | What | Result |
|---|---|---|
| 8 | Open the favourites, move left and right for 20 s | |
| 9 | Unplug the HDMI cable, plug it back in | |
| 10 | TV to standby and on again: the music must go on | |

**The M-DAC's own check: passed on 30 December 2026.** "Data is accurate" for both
of Audiolab's files, 16-bit/44.1 kHz and 24-bit/96 kHz: bit-perfect up to the inside
of the M-DAC. To repeat it: stop the music, choose the M-DAC's bit-perfect test, then
(5 minutes per file)

    ssh -t petalinux@192.168.1.47 'cd ~/mdac && sudo mdac-play audiolab-16-44.wav audiolab-24-96.wav'

Only these two files work, made by Audiolab's own generator. With others, such as our
six `PerfectTest` files, it says "replay the test file".

**If something is wrong**: note the time and the row, and leave the box on; the
monitor keeps a log. Wrong only with HDMI on: unplug it, the music side can stay
as it is. Wrong also with HDMI out: it may be the new design, tell Claude before
going back to an older version.

## 2. The Philips 55OLED706 (15 min)

**30 December 2026:** picture, favourites and remote work, also after unplugging and
plugging in. The double arrow (fast forward) now means next song, in the next bundle.
Not reported: colours, edges, rows 6 and 7.

So far only a Panasonic of 2011 was tried. In the TV's settings, switch EasyLink
on. Plug in, choose the input, wait 10 s.

| | What | Result |
|---|---|---|
| 1 | The page appears; nothing cut off at the edges | |
| 2 | Colours: a cover you know, skin, red | |
| 3 | Arrows open the favourites; OK starts one, once | |
| 4 | Back closes them; play, pause, next if the remote has them | |
| 5 | Another input and back: the picture returns, the keys still work | |
| 6 | TV off: the music goes on. Start music from the phone: **the TV stays off** | |
| 7 | Restart the box with the TV on this input: picture and keys come back | |

No keys: say so while the TV is still on the box's input, and the box can record
what the TV sends. The box sends no sound over HDMI, so the TV is silent.

## 3. CD pre-emphasis (5 min)

Done on 30 December 2026: the M-DAC corrects old CDs itself when the box sends the
flag. See `docs/pre-emphasis-test.md`.

## 4. Kept radio songs (10 min)

On http://192.168.1.47/#/kept, play five songs, from FIP and Radio Paradise.

| Song | Start: too early, right, cut | End: too late, right, cut |
|---|---|---|
| | | |
| | | |
| | | |
| | | |
| | | |

A few extra seconds at both ends are intended.

## Not on this day

The J-Test (jitter) needs an RCA cable and something to record with. The backup
clock is discussed after it; nothing is built before that.

## Before the day (Claude)

- [x] `tests/board/check.py` with the picture on: 30 of 30 passed, 28 December
  2026, bundle 20261228201202 (44.1 to 192 kHz, rate changes, impatient clicks)
- [x] the same with the HDMI cable out: 30 of 30, same evening
