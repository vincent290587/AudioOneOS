# AudioOne

PetaLinux 2025.1 project (Linux side) for the MYIR Z-turn v2 (Zynq-7010).
The programmable logic (PL) comes from the Vivado project
[audio_fpga](../audio_fpga), and Linux loads it at runtime through the FPGA
manager.

**Branch `audio-board`:** an audio hub. The audio board (plugged into the IO
cape's J3) brings three inputs (S/PDIF in, a USB-to-I2S interface on its H1
header, a Bluetooth module) that the PL captures to DDR, plus the S/PDIF
output; network sources (Spotify Connect, UPnP, AirPlay) play from Linux. The
LCD and touchscreen are gone: J3 shares its pins with the LCD connector. The
LCD version is on branch `fpga-overlay`. Plan and status:
`audio_fpga/docs/audio-board-plan.md`.

## Layout

| Path | What it is |
|---|---|
| `design_1_wrapper.xsa` | Hardware description, a copy of `audio_fpga/design_1_wrapper.xsa` (`HARDWARE_PATH`) |
| `project-spec/configs/config`, `rootfs_config` | PetaLinux system and rootfs configuration |
| `project-spec/meta-user/recipes-bsp/device-tree/files/system-user.dtsi` | Base device tree: board and PS peripherals only (no PL nodes) |
| `project-spec/meta-user/recipes-bsp/device-tree/files/pl-custom.dtsi` | Additions to the PL overlay (formatter ↔ S/PDIF/I2S links for the sound cards, GPIO line names, nRF UART, AFI, SPI0 with the TFT and touch) |
| `project-spec/meta-user/recipes-firmware/audio-fpga` | Firmware app: bitstream + overlay installed in `/lib/firmware/xilinx/audio-fpga/` |
| `project-spec/meta-user/recipes-kernel/linux` | Kernel config fragments (`tft.cfg`: ILI9341 + touch) and the audio driver patches |
| `project-spec/meta-user/recipes-user` | Audio apps: `audiohub` (source selector), `audiolib` (library page), `nowplaying` (TFT screen), `spdifmon` (S/PDIF output monitor, bit-perfect check), `soloist` (Spotify Connect: Spotify Soloist runner and libpulse shim), gmrender-resurrect, librespot, spotifyd, mdac |
| `project-spec/meta-user/recipes-multimedia/shairport-sync` | AirPlay receiver (classic AirPlay) |
| `project-spec/meta-user/recipes-multimedia/librespot` | Spotify Connect, prebuilt; not in the image (see below) |
| `tools/noboard-dtbo.sh` | Makes the overlay variant for a board without the audio board |
| `tools/emphasis-test.py` | On the board: plays a WAV announced with or without CD pre-emphasis in the S/PDIF channel status, to hear whether the DAC corrects it (`docs/pre-emphasis-test.md`) |
| `tools/make-dop-test.c` | Writes a DSD64 test tone as a DoP WAV (DSD over PCM), to see whether the amplifier decodes DoP |
| `tools/soloist-update.sh` | Installs or updates Spotify Soloist (the user's own download) on the board |
| `tools/spotify-link.py` | Links the starred list to a Spotify playlist from a PC (the status page does it too) |
| `tools/build-librespot.sh` | Cross-builds librespot with a rustup toolchain (`tools/librespot-patches`) |
| `docs/ab-update-spec.md` | Specification (not implemented yet) of A/B updates with RAUC, a read-only root, QSPI boot and a QSPI recovery system |

Board peripherals in the base tree: Ethernet (GEM0), USB host (ULPI), SD,
QSPI flash (W25Q128), PS I2C0 (LM75 temperature, ADXL345 accelerometer), user
LEDs and the K1 key. Memory reservations: `0x3000_0000` (16 MiB DMA tests),
CMA 128 MiB at `0x3100_0000`, `0x3FC0_0000` (4 MiB, the LCD framebuffer on
the LCD branch; unused here).

## Build

```bash
source ../../petalinux20251/settings.sh
petalinux-build
petalinux-package boot --u-boot --force    # BOOT.BIN = FSBL + U-Boot (no bitstream)
```

Downloads and sstate are shared with the other PetaLinux projects in
`/mnt/hdd0/Sandbox/downloads` and `/mnt/hdd0/Sandbox/sstate-cache`.

### Updating the PL

1. Rebuild in `audio_fpga` (see its README) and copy its
   `design_1_wrapper.xsa` here.
2. `petalinux-config --get-hw-description=$PWD/design_1_wrapper.xsa --silentconfig`
   Without it the overlay is built from the previous XSA, with no error.
3. If addresses, interrupts or IP settings changed, update `pl-custom.dtsi`.
4. `petalinux-build`

## HDMI

`hdmi_out` in the PL and the Z-turn's SiI9022A, drivers `audioone-hdmi`
(kernel patch 0011) and `sii902x`: 720p and 1080p, RGB565, no sound. The
output is off until a program sets a mode; `/dev/fb0` stays the TFT.
`hdmi-test` on the box lists the screen's modes, shows colour bars
or times page flips. Design: audio_fpga `docs/hdmi-plan.md`.

The TV's remote comes over the same cable (HDMI CEC; Philips calls it
EasyLink): the SiI9022A has a CEC controller, which patch 0012 adds to
`sii902x` as `/dev/cec0`. `hdmi-test remote` prints the keys the TV passes on
(stop tvscreen first). After the cable or the TV was away, the program that
shows the picture has to ask for the modes again, or the remote has no address.
A Panasonic of 2011 passes the keys on only after it is told that a menu is
open (`<Menu Status>`, sent with every picture and every claim).

`tvscreen` is the page on the TV: a large cover, the song, and six favourites
(`/etc/tvscreen.conf`, or `/data/etc/tvscreen.conf` for this box alone).

| Key | |
|---|---|
| arrows, OK | bring up the favourites, move, play the chosen one |
| Back | put them away (they go by themselves after 10 s) |
| play, pause, next, previous | control the music, where the source allows it |

- The box never wakes the TV: the picture comes when the TV is on and shows
  this input. The TV's standby stops the picture, never the music.
- Nothing playing for 10 minutes: the picture goes off, until music or a key.
  The layout wanders by a few pixels, for OLED TVs.
- What plays comes from `/api/status`, through nowplaying's own code.
- On the box (Pillow, one core, nice 10): a new song about 1.3 s, the
  favourites 0.5 s, moving among them 25 ms, the progress bar 1 % of a core.
  Hence the caches and the parts drawn on their own.
- `tvscreen --png x.png --api http://BOX --favourites 1` draws it on a PC.

Tried on the board on 2026-12-28 with a Panasonic of 2011: 1080p60, colours,
edges and the remote's arrows and OK. The sound with this PL design is still to
be listened to, and the Philips to be tried: `docs/listening-day.md`.

## PL loaded at runtime (FPGA manager)

`CONFIG_SUBSYSTEM_FPGA_MANAGER=y`: BOOT.BIN carries no bitstream and the base
`system.dtb` has no PL nodes. Until the overlay is loaded, the PL is
unconfigured: no audio, audio-board GPIOs, HDMI or RGB LED.

- Anything that references a PL node goes in `pl-custom.dtsi`, never in
  `system-user.dtsi` (the base tree would fail to build).
- `device-tree.bbappend` sets `YAML_OVERLAY_CUSTOM_DTS = "pl-final.dts"` so
  the device-tree generator (DTG) includes `pl-custom.dtsi` in the overlay,
  and copies ours over the empty one DTG generates. The result is
  `images/linux/pl.dtbo`.
- The `audio-fpga` firmware app (class `dfx_dtg_zynq_full`) builds its own
  `audio-fpga.bin` (bootgen-processed) and `audio-fpga.dtbo` from the same
  XSA and `pl-custom.dtsi`; its `files/` are symlinks to them.

On the board, as root:

```bash
fpgautil -b /lib/firmware/xilinx/audio-fpga/audio-fpga.bin \
         -o /lib/firmware/xilinx/audio-fpga/audio-fpga.dtbo   # load
fpgautil -R -n full                                           # unload (lowercase: -n Full exits 0 and does nothing)
```

Check that it worked: `cat /sys/class/fpga_manager/fpga0/state` shows
`operating`, and:

| Check | Expected |
|---|---|
| `aplay -l` | `xlnx-spdif-snd-card-0`, playback (S/PDIF out) |
| `arecord -l` | `xlnx-spdif-snd-card-0` capture (S/PDIF in), `xlnx-i2s-snd-card-0` (H1 USB interface) |
| `gpioinfo` | `h1_mute` … `h1_f3`, `h1_active`; `ox2_from_tx`, `out_bypass`, `txclk_osc`, `txclk_48k`; `ledB`/`ledG`/`ledR` |
| `cat /sys/class/drm/*HDMI*/status` | `connected` with a screen on HDMI |

The formatter driver builds the cards itself from each formatter's
`xlnx,tx`/`xlnx,rx` links (`sound/soc/xilinx/xlnx_pl_snd_card.c`); a
`simple-audio-card` node isn't needed.

The audio clock mux (`txclk_osc`, `txclk_48k`) belongs to the kernel: the
overlay describes it as two `gpio-mux-clock` nodes, and the S/PDIF card
selects the oscillator for each stream's rate family. Without the audio
board fitted, that switches to a stopped oscillator and the stream stalls
(EIO) until the PL is reloaded; use the no-board overlay instead (below).

To try another bitstream with the same overlay, its file name must match
the overlay's `firmware-name` (`audio-fpga.bin`): `fpgautil` copies `-b`
into `/lib/firmware` under its own name.

### Audio clock: both rate families

The S/PDIF TX and RX and formatter_0's `aud_mclk` share one audio clock
(`audio_board_glue` in the PL): the internal MMCM (45.157 MHz), or the audio
board's CR45 (45.1584 MHz, 44.1 kHz family) or CR49 (49.152 MHz, 48 kHz
family). `pl-custom.dtsi` declares the oscillators as fixed clocks and the
two muxes as `gpio-mux-clock` nodes on `axi_gpio_route` lines 2 and 3.
`0003-xlnx_pl_snd_card-spdif-family-clock.patch` makes the card ask for
1024 × 44.1 kHz or 1024 × 48 kHz, and the clock framework picks the
oscillator. The patch also refuses a capture in the other family while
playback is set up, and the reverse, since both share the clock.

No audio board fitted: `tools/noboard-dtbo.sh` writes a copy of the overlay
with both oscillator rates set to 0. The mux then stays on the MMCM, 44.1 kHz
plays and 48 kHz-family streams fail cleanly in `hw_params`. Install it as
`/lib/firmware/xilinx/audio-fpga-noboard/audio-fpga-noboard.dtbo` and set
`DTBO=` to that path in `/etc/default/audiohub`. **Remove that file once the
audio board is fitted.**

Clock nodes added by `pl-custom.dtsi` must go under `&amba`. A second
`&fpga_full` block makes a second fragment targeting the FPGA region, which
then refuses the overlay ("Region already has overlay applied").

## Audio hub

At boot, `/etc/init.d/audiohub` (S94) loads the PL design and its overlay
(unless the S/PDIF card already exists) and starts `/usr/bin/audiohub`.
Sources and their settings are in `/etc/audiohub.conf`; the current state is
in `/run/audiohub.json`; logs go to syslog.

| Source | How it reaches Linux | Active when |
|---|---|---|
| `spdif` | S/PDIF receiver → formatter_0 S2MM | a short capture probe gets non-silent data, or (`companion = h1`) its carrier has been seen and H1 plays; played through the PL bypass (`out_bypass`), not through Linux |
| `h1` | `i2s_rx_h1` → formatter_h1 | a probe gets non-silent data (and `h1_dsd_on` is low) |
| `bt` | `i2s_rx_bt` → formatter_bt | a probe gets non-silent data |
| `airplay` | shairport-sync → `hw:Loopback,0,0` | the loopback subdevice runs and shairport-sync's metadata heartbeat (`phbt`, UDP 127.0.0.1:5555) is under 2.5 s old |
| `upnp` | gmrender-resurrect → the S/PDIF output itself (ALSA `spdif_out`: the TX in S24_LE only; type `direct`) | gmrender reports PLAYING or TRANSITIONING |
| `spotify` | Spotify Soloist → libpulse shim → `hw:Loopback,0,2` | the loopback subdevice runs (the shim keeps it running with silence for 2 min after a pause); `pause_cmd` pauses it when another source takes over |

The newest source to start wins; when it stops, the output falls back to
the highest-priority source still active. audiohub copies the source to the
S/PDIF output with `alsaloop`, at the source's own rate (a probe measures
the rate of the I2S and S/PDIF inputs). For S/PDIF in it uses the hardware
bypass instead. Sound cards are found by their formatter's address, since
card numbers change between boots.

UPnP skips alsaloop: gmrender opens the S/PDIF output itself, so nothing is
lost when a track starts (through the loopback, the first 0.7-0.9 s after
idle were). That needs three things:

- gmrender patch 0001: it holds the device only while it plays or is
  paused (closing it 0.5 s after the last stream ends), ends the stream as
  stopped on any error, and when the device is busy or refuses the rate (the
  RX holds the shared clock in the other family) it retries for 5 s from
  the start of the stream, with the transport PLAYING. Patch 0002 fixes its
  logging, which crashed it on every error.
- ALSA PCM `spdif_out` (`/etc/alsa/conf.d/60-spdif-out.conf`): the TX in
  S24_LE only, and the sink `audioconvert dithering=none noise-shaping=none
  ! alsasink`: 16-bit is padded, 24-bit passes, float is converted once.
- GStreamer base plugins patch `0001-audiobasesink-keep-every-sample`
  (`recipes-multimedia/gstreamer`): the sink keeps every sample at stream
  starts and at gapless format changes.
- audiohub: another source taking over sends gmrender a UPnP Stop and waits
  for the device to close; UPnP taking over stops alsaloop, and gmrender's
  retry gets the device. The RX is probed only in the family the output
  plays in.
- The PL (audio_fpga `audio_board_glue`): `out_bypass` applies only while
  the transmitter is quiet; the transmitter takes O_SPDIF when it starts,
  after a 2.8 us rest of the line (its output is delayed 128 clocks). So the
  idle bypass stays on and needs no software to turn it off in time.
  This audiohub needs that bitstream: with an older one, UPnP would play
  under the bypass and not be heard.

`/run/audiohub.json`'s `bypass` says whether O_SPDIF carries the input (line
on and transmitter not running); `bypass_line` is the GPIO itself.

- shairport-sync 5.8.2 (`recipes-multimedia/shairport-sync`): classic
  AirPlay, advertised by Avahi as "AudioOne"; FFmpeg decodes the ALAC
  stream (lossless). Built `--with-metadata`: a paused sender keeps its
  session, and shairport-sync can keep the loopback running, so audiohub
  follows the metadata heartbeat instead of the ALSA state alone.
  `interpolation = "basic"`: to stay in sync it inserts or drops a whole
  frame now and then and leaves every other sample alone (5.x's default
  recodes whole packets). Classic, not AirPlay 2, by choice: shairport-sync
  has no remote control for AirPlay 2 senders, and classic AirPlay's DACP
  lets the screen's buttons control the iPhone or Mac. AirPlay 2 would
  also need nqptp, libplist, libsodium and libgcrypt.
- gmrender-resurrect: UPnP/DLNA renderer "AudioOne". The recipe fixes
  upstream's init script, which pointed at `/usr/local/bin` and a `pi` user,
  and starts it at 0 dB instead of -10 dB (volume is set on the amplifier).
  No AAC decoder: MP3, FLAC, WAV, Ogg Vorbis and Opus play.
- The kernel has `CONFIG_SND_ALOOP=y` (`audio-board.cfg`).
- chrony sets the clock at boot (the board has no RTC and otherwise starts
  in 2018, which breaks TLS).
- librespot (Spotify Connect) is **not in the image**. Since Nov 2026
  Spotify refuses the audio keys librespot asks for, on most accounts
  ("error audio key 0 1", librespot issue #1649; the maintainers know no
  workaround). Tested 2026-12-17 with v0.8.0: it logs in, then skips every
  track. To try again: run `tools/build-librespot.sh` (rustup with the
  `armv7-unknown-linux-gnueabihf` target; links against the PetaLinux
  build's glibc and alsa-lib with its cross gcc), then add `librespot` to
  `IMAGE_INSTALL` in `layer.conf`. PetaLinux's own Rust (1.75) is too old
  for librespot (1.85+). The patch in `tools/librespot-patches` lets
  discovery listen on IPv4: this kernel has no IPv6. Settings are in
  `/etc/default/librespot` (24-bit, no dither, full start volume, Avahi).

### Spotify Connect (Spotify Soloist)

Spotify Soloist (Aug 2026) is Spotify's own headless Connect client; it
replaces librespot. Pick "AudioOne" in any Spotify app. With Lossless
chosen in the app it plays FLAC 16 or 24-bit at 44.1 kHz, and arrives on the
S/PDIF wire bit-perfect (checked below).

- **Not in the image.** Spotify asks not to redistribute it, and every build
  expires after 90 days. Download the ARMv7/ARM32 Linux build from
  developer.spotify.com (Soloist → Downloads and updates), then
  `tools/soloist-update.sh soloist_release_arm32.tar.gz`: it copies the
  binary to `~/soloist` on the board (`/data`, kept across A/B updates).
  The service picks a new binary up within a minute. The status page shows
  when the build expires (red under 14 days); an expired build waits for a
  new one.
- **First install only:** an API key from a Premium account (Spotify for
  Developers dashboard), stored on the board without it showing anywhere:
  `ssh -t petalinux@audioone.local 'read -rsp "API key: " K; echo; printf
  "%s\n" "$K" | ~/soloist/soloist setup-api-key --data-dir ~/soloist/data'`.
  Then select AudioOne once in a Spotify app (it logs in and keeps the
  credentials in `~/soloist/data`).
- **Audio path.** Soloist plays only through PipeWire or PulseAudio. The
  `soloist` recipe's `/usr/lib/soloist/libpulse.so.0` (`pulse_alsa.c`)
  implements the part of the PulseAudio client API it uses and writes the
  stream into `hw:Loopback,0,2` at its own rate as S32_LE: no mixing,
  resampling or volume. Soloist hands over FLOAT32; 16- and 24-bit values
  are exact in a float, and the shim's ×2^31 is exact. Volume requests are
  ignored (the volume is the amplifier's); Soloist runs with
  `--volume-passthrough --volume-normalization off -i 100`.
- **Pauses and starts.** audiohub routes the loopback only while it runs,
  and alsaloop needs a moment to start, which cut ~0.5 s off every resume.
  The shim keeps the loopback running with digital silence for 2 min after
  a pause (`HOLD`), and puts 1.5 s of silence ahead of a start after a stop
  (`LEADIN`).
- **Service.** `/etc/init.d/soloist` (S96) runs `soloist-run` as petalinux:
  it restarts Soloist when it exits or when its binary changes, and logs to
  syslog (tag `soloist`). Settings: `/etc/soloist.conf`, overridden by
  `/data/etc/soloist` (device name, WebSocket address, hold, lead-in).
  The WebSocket API listens on 127.0.0.1:8765 only (it has no
  authentication). `soloist-ctl pause|play|next|prev|now|status|trace`.
- **Integration.** audiolib follows Soloist's events (`soloist-ctl trace`):
  `"spotify"` in `/api/status` (track, artist, album, cover, position,
  quality, check), `/api/control` goes to Spotify while it holds the output
  (or is paused and nothing else plays), and a star keeps `spotify_uri` and
  `spotify_url`. nowplaying shows it (SPOTIFY chip, cover, progress) and K1
  controls it. audiohub pauses it when another source takes over.
- **Stars → Spotify playlist.** audiolib copies every starred song to the
  private playlist "AudioOne ★" in the listener's account (Web API): a
  Spotify star as its track, any other star (radio, AirPlay, library) by a
  search that must match artist and title (else "not found": it stays in
  the AudioOne list only). Unstarring removes it; a track already in the
  playlist isn't added twice; a deleted playlist is made anew. Linking
  (PKCE, no client secret): a Spotify app at developer.spotify.com/dashboard
  (Premium owner) with the Web API and Redirect URI
  `http://127.0.0.1:8888/callback` (Spotify allows plain http only on a
  loopback address, and not `localhost`), then on the status page: Client
  ID, Link, agree, paste back the 127.0.0.1 address the browser ends on
  (it needn't load), Finish. Works from any browser on the LAN; or
  `tools/spotify-link.py CLIENT_ID` on a PC. The refresh token is in
  `~/soloist/data/webapi.json` (0600) and lasts 180 days (the status page
  counts down). Uses the February 2026 API (`POST /me/playlists`,
  `/playlists/{id}/items`, search limit 10).
- **Bit-perfect checks.** Per track, the shim counts samples off the 16-
  and 24-bit grids: a lossless track that Soloist passes unchanged stays
  exactly on its source's grid (any gain, loudness normalisation, dither or
  resampling knocks it off), shown as "Lossless, bit-perfect" on the screen
  and the status page. End to end, `soloist-wirecheck [seconds]` pauses,
  plays, pauses again and compares the shim's hash of the samples it played
  with spdif_mon's sum over the same window (the same per-sample hash as
  pcmhash; silence adds nothing, so no alignment is needed). Tested
  2026-12-21: 16-bit lossless, 1,794,797 non-zero samples, sums equal, and
  the same across a cold start (alsaloop restarted, the lead-in absorbing
  it); a 24-bit lossless track stayed on its grid (1.4 M samples). Lossy
  streams (Ogg, tier "high") are off any grid by nature: not checkable.

## Music library page

`audiolib` (recipe `recipes-user/audiolib`) serves a web page on port 80,
http://AudioOne.local/, that lists the music library of one UPnP media
server and plays it on the board. The server is named in
`/etc/audiolib.conf` (default: the ZyXEL router's MiniDLNA, "ZyXEL Digital
Media Server") and found by SSDP, with a fallback URL.

- Browse by album (with art where the server has it), artist, genre,
  folder, playlist or all tracks; search by title, artist or album. Each
  track shows its sample rate (MiniDLNA doesn't report bit depth).
- A click plays the track through gmrender (the board's UPnP renderer), and
  then the rest of its album or listing: audiolib advances its queue when
  gmrender stops at the end of a track, and drops it when another
  controller takes over.
- The bottom bar shows the track, and its rate next to the rate the S/PDIF
  TX actually runs at ("native rate" or "resampled"), or "USB S/PDIF
  bypass".
- Python standard library only; `/api/browse`, `/api/search`,
  `/api/radios`, `/api/status` (GET) and `/api/play`, `/api/control`
  (POST, JSON).

### Internet radio

The Radio tab (the page's first) plays these stations through gmrender,
each at the best quality the station streams:

| Station | Stream | Decoded to | Out |
|---|---|---|---|
| FIP, and its webradios Rock, Jazz, Groove, Monde, Nouveautés, Reggae, Electro, Metal, Pop, Hip-Hop | `icecast.radiofrance.fr/<name>-hifi.aac`: AAC 192 kbit/s, 48 kHz (no lossless exists) | 32-bit float | 48 kHz, S24 |
| NTS 1, NTS 2 | `stream-relay-geo.ntslive.net/stream`, `/stream2`: MP3 256 kbit/s, 44.1 kHz (their only stream) | 32-bit float | 44.1 kHz, S24 |
| France Musique | `icecast.radiofrance.fr/francemusique-hifi.aac`: AAC 192 kbit/s, 48 kHz | 32-bit float | 48 kHz, S24 |
| Radio Paradise: Main, Mellow, Rock, Global | `stream.radioparadise.com/{flac,mellow-flac,rock-flac,global-flac}`: Ogg FLAC 16-bit 44.1 kHz, **lossless** | S16, unchanged | 44.1 kHz, S24 (the 16 bits padded, not altered) |

- Decoding: gstreamer1.0-libav (FFmpeg). The gmrender recipe's init
  script sets `GST_PLUGIN_FEATURE_RANK` so `avdec_aac` and
  `avdec_mp3float` win over `mpg123audiodec`, which would pick S16. The
  float goes into the loopback unchanged and is converted to 24-bit once,
  at the S/PDIF TX. The rate is never changed (see UPnP below). FLAC from
  the library keeps its own format (S16 or S24), bit-exact.
- The plugin carries Yocto's `commercial` license flag (patented codecs);
  `petalinuxbsp.conf` accepts `commercial_gstreamer1.0-libav`.
- Now playing: Radio France's livemeta API (`api.radiofrance.fr/livemeta/pull/<id>`;
  France Musique, id 4, mostly gives the show rather than the piece),
  `www.nts.live/api/v2/live` and
  `api.radioparadise.com/api/now_playing?chan=<0-3>`, cached 15 s, with
  cover art. The ids of
  FIP Pop and Hip-Hop are unknown, so those two show only the station name.
- A dropped stream is restarted after 2 s.
- Checked on the board: FIP reaches the loopback as FLOAT_LE 48000 and the
  TX runs S24_LE 48000; NTS 1 FLOAT_LE 44100, TX S24_LE 44100; Radio
  Paradise S16_LE 44100, TX S24_LE 44100.
- Not added: Mother Earth Radio (FLAC up to 24/192) refuses connections
  from this network (HTTP 403); KEXP (AAC 160 kbit/s) is below the others.

## Now-playing screen

A 2.8" ILI9341 320x240 SPI TFT with an XPT2046 resistive touch controller,
on the IO cape's J6 (audio_fpga `docs/cape-pins.md`). `nowplaying` (recipe
`recipes-user/nowplaying`) shows the source, album art, title, artist,
album, a progress bar (or LIVE for radio) and three touch controls:
previous, play/pause, next. With nothing playing it shows a clock.

Wiring (J6 pin → module pin):

| J6 | Signal | Module |
|---|---|---|
| 1 | SCK | SCK and T_CLK |
| 5 | MOSI | SDI (MOSI) and T_DIN |
| 2 | MISO | T_DO only (the panel's SDO isn't tri-stated on most modules; the driver never reads it) |
| 3 | TFT CS | CS |
| 4 | touch CS | T_CS |
| 6 | D/C | DC |
| 7 | RESET | RESET |
| 8 | touch IRQ | T_IRQ |
| 3.3 V / GND | power | VCC, LED / GND (at 3.3 V; on modules with a regulator, check its jumper) |

- PL: PS SPI0 and three EMIO GPIOs (54 touch IRQ, 55 D/C, 56 RESET),
  audio_fpga `bitperfect` ee687f8.
- Kernel: tinydrm `ili9341` with fbdev emulation (`/dev/fb0`, RGB565,
  landscape via `rotation = <90>`), `ads7846` for the touch
  (`/dev/input/event*`), no framebuffer console (`tft.cfg`).
- Device tree: the SPI0 node and its two devices are in the PL overlay
  (`pl-custom.dtsi`), because the pins only exist once the bitstream is
  loaded. The base DT and FSBL come from an XSA without SPI0, so the
  overlay also sets SPI0's reference clock to 166.7 MHz
  (`assigned-clock-rates`); the panel then runs at 20.8 MHz.
- What it shows:
  - **Library/UPnP**: audiolib's `/api/status` (track, art, position, the
    loopback's rate and depth). Prev/next step through audiolib's queue.
  - **Radio**: the station's now-playing and art, LIVE. Prev/next change
    station, in the Radio tab's order.
  - **AirPlay**: shairport-sync's metadata pipe
    (`/tmp/shairport-sync-metadata`, now with `include_cover_art`): title,
    artist, album, cover, progress. The controls send DACP commands
    (`playpause`, `nextitem`, `previtem`) to the sender, at the address,
    port and Active-Remote token shairport-sync puts in the metadata
    (`clip`, `dapo`, `acre`); they stay grey until the sender's DACP port
    is known.
  - **USB**: the S/PDIF bypass, no metadata; the rate the S/PDIF monitor
    measures.
  - With the S/PDIF monitor running (see below), the quality line shows
    the rate and bit depth actually on the wire, and a line under the
    album the bit-perfect verdict for library tracks.
- Only the rows that change are written to the framebuffer, so the
  once-a-second progress update sends about 20 rows over SPI. The service
  runs at nice 10.
- Touch calibration: `/etc/init.d/nowplaying stop; nowplaying --calibrate`,
  then tap the four crosses; it saves `[touch]` in `/etc/nowplaying.conf`.
  The clock's timezone is a POSIX TZ string in the same file (the image has
  no zoneinfo).
- Preview on a PC (Pillow installed): `nowplaying --png out.png --api
  http://AudioOne.local --once`.
- Status (2026-12-19, no panel connected yet): the new bitstream and
  overlay are installed and tested on the board. SPI0 probes from the
  overlay (`spi1.0` panel, `spi1.1` touch; the QSPI flash is bus 0),
  SPI_CLK_CTRL reads divisor 6 (166.7 MHz), and the S/PDIF TX plays at
  44.1-192 kHz. The kernel, Pillow and nowplaying are staged in
  `~/bringup/staged/tft/install-tft.sh` (needs root). With the rpms unpacked
  by hand, `nowplaying` renders on the board in about 36 ms, plus about
  30 ms to pack RGB565 and write the changed rows.

## S/PDIF output monitor

audio_fpga's `spdif_mon` block (`0x43C9_0000`) decodes the O_SPDIF line
itself, after the transmitter and the bypass mux, so it sees exactly what
the amplifier receives from any source. `spdifmon` (recipe
`recipes-user/spdifmon`, S95, runs as root for `/dev/mem`) reads it ten
times a second and writes `/run/spdifmon.json`; audiolib passes it on as
`monitor` in `/api/status`, and the screen and the library page show it.

- **Rate**: 200 MHz cycles (a PLL on the PS clock) per 16384 frames, from
  preamble timestamps taken as the transitions arrive, so to well under
  1 ppm of the PS crystal (whose own tolerance is the real limit), e.g.
  `44100.48 Hz`.
- **Bit depth**: the lowest sample bit that changes over 5 s. A 24-bit
  stream whose low 8 bits never move is reported as 16-bit; digital
  silence as none.
- **Peaks** per channel (dBFS), **DoP** markers (0x05/0xFA alternating),
  the **channel status** bytes, parity errors.
- **Bit-perfect check** for UPnP tracks (the library page, or any UPnP
  controller), FLAC and WAV: the PL keeps a 64-bit sum, over every non-zero
  sample s of channel c, of MurmurHash3's `fmix32(s | c << 24)` (s as the
  24-bit word on the wire, a 16-bit sample is s << 8), and a count of those
  samples. When gmrender starts a track, spdifmon downloads the same file
  from the media server and `pcmhash` decodes it (libFLAC, which also
  checks the file's own MD5) and computes the same sum. The track is
  **verified** when two snapshots, the first in the silence before the
  track, differ by exactly that sum and count. Silence adds nothing, so
  padding, gaps and underruns don't matter; one altered, lost or repeated
  sample anywhere in the track does. Verdicts: `verified`, `mismatch`,
  `incomplete` (skipped, seeked, or no silence before the track), `n/a`
  (lossy formats, radio streams).
- `spdifmon --status` prints the JSON, `spdifmon --watch` the live
  registers, `spdifmon --hash FILE|URL` what pcmhash computes.
- The decoder buffers 64 transitions, sets its thresholds from them, then
  decodes them, so it loses nothing when the line starts; when the line
  stops it completes the last subframe. Every non-zero sample of a stream
  counts.

Checked on the board (2026-12-20, audio_fpga with `spdif_mon`):

- `mdac-play` of the six `*_PerfectTest.wav` (16/24-bit, 44.1-192 kHz):
  the hash and the count of non-zero samples on the wire equal pcmhash's
  for every file, with no parity errors; effective depth 16 or 24 as
  expected; rates 44100.48, 48000.47, 96000.93, 192001.86 Hz (+10 ppm
  against the PS crystal at every rate, so it is the reference that is
  off, not one oscillator).
- The DoP test file sets the DoP flag on the wire.
- pcmhash on the board: a 5:16 16/44.1 FLAC from the media server over
  HTTP in 7.7 s, FLAC MD5 ok.
- **Found by the monitor, and fixed: the UPnP path dropped samples.** Every
  sample that reached the wire was unchanged, but some never did. Through
  the loopback, the first track after idle lost its first 0.7-0.9 s
  (audiohub started alsaloop within its 1 s poll; snd-aloop discards what
  nothing captures), and alsaloop lost ~20 ms when it started. gmrender now
  plays to the output itself (see Audio routing). Making that bit-perfect
  took more fixes, each found with the monitor:
  - GStreamer chose S16 for 24-bit streams (playbin's volume element takes
    no S24_32LE), dithering them to 16 bits: `spdif_out` offers S24_LE only
    and the sink is `audioconvert ! alsasink`.
  - The PL switched from the USB stream straight into the transmitter's,
    a splice the monitor (and a DAC) can misread: the transmitter is
    delayed 128 clocks, so the line rests ~2.8 us between the two.
  - GStreamer's audio sink (patch `0001-audiobasesink-keep-every-sample`)
    dropped the end of a track at a gapless format change, then the start
    of the next (its clock restarted ~180 us late), and the first sample of
    every FLAC stream (a rounding error in its start clipping).
  - gmrender crashed on any error (`%ld` with a 64-bit `tv_usec`, patch
    0002), dropped its URI when a start attempt failed, and answered Play
    with an error while the output was busy.

  Checked on the board with the patched gmrender and the bypass line on
  (`~/bringup/gmr/gmrtest.py`): cold starts at 16/44.1 and 24/192, gapless
  queues 16/44.1 -> 24/96 (clock family change) and 24/96 -> 24/192 (3
  times each), the output held by another program for 2 s (gmrender
  retries), the RX holding the other clock family, and a 2:53 16/44.1 FLAC
  from the media server: every one bit-perfect, first sample to last.
  Stop releases the device.
  The channel status the TX sent was all zero (consumer, 44.1 kHz, no word
  length) at every rate. Fixed by kernel patch
  `0006-xlnx_formatter_pcm-real-channel-status.patch`: the TX core has no
  channel-status registers (CSTATUS_REG = 0), but the audio formatter
  inserts the C bits when it builds AES3 from PCM, from its CH_STS
  registers, which it latches when the DMA starts. The driver now writes
  consumer status there in hw_params: PCM, copying permitted, general
  category, the stream's rate, and word length 16 (S16_LE) or 24 (S24_LE;
  gmrender always plays S24, so 16-bit tracks are announced as 24-bit words,
  whose low 8 bits are zero). spdifmon decodes it (`announced`: rate,
  bits, audio) and sets `announced_ok` when the announced rate is the
  measured one; the web page flags a mismatch.

### Glitches, clocks and the TX preroll (monitor version 2)

audio_fpga's monitor version 2 (`VERSION` = 2 at 0xFC) adds, and spdifmon
reports under `monitor` in `/api/status` and on the status page ("Signal
integrity"):

- **Glitch counters**, since spdifmon started: *breaks* (the line rested,
  then came back within the same stream: an underrun or a splice), *gaps*
  (at least 4 frames of digital silence on both channels between two
  stretches of audio: a dropout, or a silence in the music), *clicks*
  (|s[n] - 2 s[n-1] + s[n-2]| over full scale on a sample, not with DoP),
  parity errors, streams started. Each new one is logged (`glitch: ...` in
  syslog, at most one line per kind per 10 s).
- **Capture buffer**: the PL keeps the last 32768 subframes on the wire
  (sample, V/U/C/P, preamble, "after a rest", "click") and freezes them
  around an event, half before, half after. spdifmon keeps it armed on
  break and parity (rare, real faults; a gap also comes with every silence
  between tracks), saves each capture in `/run/spdifmon/captures`
  (JSON, the last 8) and re-arms. `spdifmon --capture-on
  acquired,lost,break,click,gap,parity|default|now` changes what it waits
  for (until spdifmon restarts; `capture_on` in the settings for good), and
  `spdifmon --show FILE [N]` prints the frames around the trigger. At
  192 kHz the buffer holds 85 ms, at 44.1 kHz 370 ms: enough to see what
  happened at a rate change ("acquired") or a glitch.
- **Clock meters**: the CR45 and CR49 oscillators, counted over 1 s of
  FCLK0 (the PS crystal), with the extremes since start and the board
  temperature (the LM75, which audiohub.init wakes after loading the PL its
  wires run through; else the Zynq die sensor), so drift with temperature shows; and which clock the
  TX runs from (the kernel's choice, from the route GPIO). The PS
  crystal is itself ~10 ppm off (see above), so the useful figure is
  `line_vs_cr45_ppm` / `line_vs_cr49_ppm`: the line's rate against the
  oscillator of its family, ~0 when the TX runs from it, the source's own
  offset when it comes through the bypass (the XMOS board's clock).
- **TX preroll**: silence before each stream the TX starts (after a stop
  or a rate change), so the DAC has locked to the new rate before the first
  sample instead of muting it. The PL holds the stream's first block, sends
  it with the audio zeroed (channel status kept, so the DAC sees the new
  rate) for the set time, rounded up to whole blocks, then the held block
  and the rest unchanged; the formatter just waits. Both go out at the
  stream's own pace (2 x fs words a second), like the formatter's: a burst
  would fill the TX FIFO, and that backlog, kept for the whole stream, was
  cut off by the stop at a gapless rate change (the outgoing track lost its
  last ~190 frames in the first test, found by the monitor). Default 200 ms;
  `preroll_ms` in the settings, 0 = off.

Settings: `/etc/spdifmon.conf`, overridden by `/data/etc/spdifmon.conf`
(`key = value`): `preroll_ms`, `capture_on`.

Checked on the board (2026-12-21): version 2 found; CR45 +11.1 ppm and CR49
+9.0 ppm against the PS crystal (itself ~+10 ppm off, see above), the USB
board's line through the bypass -2.55 ppm against CR49; with the 200 ms
preroll, the whole UPnP suite bit-perfect (cold starts 16/44.1 and 24/192,
both gapless rate changes, TX busy, RX holding the other family) and 30 of
30 gapless queue transitions in a soak; `spdifmon --capture-on now` saves
a capture. The test WAVs are synthetic (full-scale jumps, zero runs), so
the click and gap counters run high on them; on music they stay near 0.

## DSD (DoP)

`tools/make-dop-test.c` writes a 1 kHz DSD64 tone as DoP: 24-bit PCM at
176.4 kHz whose top byte alternates 0x05/0xFA and whose low 16 bits carry
the DSD bits. It goes through the normal bit-perfect path:

    cc -O2 -o make-dop-test tools/make-dop-test.c -lm
    ./make-dop-test dop64_1k.wav 20
    sudo mdac-play dop64_1k.wav

A DAC that decodes DoP shows DSD and plays the tone; one that doesn't plays
the samples as PCM, a quiet hiss. The S/PDIF monitor flags the markers
either way.

Result with the Audiolab M-DAC (original model, coax, 2026-12-20): the file
arrives intact (monitor: DoP flag) but the DAC shows no DSD and plays it as
PCM. Its DSD support is on USB only, so DSD files aren't played over S/PDIF.

## Bit-perfect playback

The amplifier recognises its verification files (`*_PerfectTest.wav`,
16/24-bit, 44.1–192 kHz) only if every sample reaches it unchanged. The
`mdac` recipe installs them in `/usr/share/sounds/mdac` (the WAVs are not
in git) and installs `/usr/bin/mdac-play`:

    sudo mdac-play                 # every file in /usr/share/sounds/mdac
    sudo mdac-play FILE.wav ...    # given files; -n leaves audiohub alone

It stops audiohub, plays each file straight to the S/PDIF device (`hw:`,
never `plughw:`) at its own rate, reads the hardware's `hw_params` back,
prints the SHA-256 of the PCM it sent, and starts audiohub again (also after
Ctrl-C). 16-bit goes out as S16_LE unchanged; packed 24-bit is
sign-extended into S24_LE, the only 24-bit container the S/PDIF driver
takes. Float, mono, 8-bit and rates outside 32–192 kHz are refused rather
than converted.

Other paths, for reference:
- AirPlay: shairport-sync writes S16 with volume ignored; alsaloop on a
  loopback source adjusts the loopback's clock ("PCM Rate Shift") and takes
  the source's format, so the samples pass unchanged. shairport-sync is
  built without soxr: it keeps sync by inserting or dropping a single frame
  now and then.
- UPnP: gmrender opens the loopback anew for each track at the track's
  rate and format, and audiohub's alsaloop (`-a 2`) follows them, so the TX
  runs at the track's own rate (checked with 44.1k, 48k, 88.2k and 96k
  tracks in a row). This needs
  `0005-ALSA-aloop-notify-lets-playback-change-params.patch`: with
  `PCM Notify` on (audiohub sets it), the loopback's playback side may
  change rate and format while the capture side stays open; without it,
  every track was resampled to the first one's rate.
  (Since then gmrender plays to the TX directly; see Audio routing.)
- Spotify: Soloist → libpulse shim → loopback → alsaloop, verified on the
  wire with `soloist-wirecheck` (see Spotify Connect).
- S/PDIF in: the PL bypass copies I_SPDIF to O_SPDIF.
- USB: the USB interface's own S/PDIF output is I_SPDIF (H1 pin 1), so
  USB audio takes the PL bypass and is bit-perfect at every rate (checked
  with the XMOS interface at 44.1k-192k; 192k needs the coax output, see
  below). The PL receiver decodes 44.1/48 kHz only (its oversampling clock
  is the 45/49 MHz audio clock), so above that audiohub learns that the
  interface plays from its I2S output on H1 (`companion = h1` in
  `[spdif]`). Once an S/PDIF carrier has been seen, H1 is never routed
  itself; it takes over only when H1 plays at 44.1/48 kHz and no carrier
  shows up for `misses` probes (an interface without S/PDIF). Then its I2S
  goes through alsaloop, which resamples.
- BT (TinySine AudioB I2S, 16-bit 48 kHz, lossy over the air): as shipped
  the module is the I2S master on its own clock, so alsaloop resamples.
  audio_fpga 38890ac adds a PL clock master: with the `bt_master` routing
  line high, the PL drives the module's BCK (3.072 MHz, 64 fs) and LRCK
  (48 kHz) from CR49, the TX's 48 kHz oscillator, and `sync = 0` copies
  the samples unchanged. It needs a module in I2S slave mode with 3.3 V
  I/O (AudioB I2S V3/V4, or a converted one); enable it in the `[bt]`
  section of `/etc/audiohub.conf` (`master_gpio = bt_master`, `sync = 0`).
  `bt_master` resets low, and audiohub leaves it low unless configured:
  with a master module fitted, both would drive the clock pins.

Buffers: `0004-xlnx_formatter_pcm-larger-buffers.patch` lets the formatter
use up to 32 periods of 50 KiB (1.6 MiB, about 1 s at 24-bit/192 kHz;
the driver allowed 6, 0.2 s), and audiohub's `alsaloop` latency is 500 ms
(`latency_us`), after a stutter heard on AirPlay.

## Board status

### Audio-board design

Checked on the board without the audio board fitted (2026-12-17, kernel with
patches 0001–0003, the loopback driver and the 8250 UART):
- Overlay loads at boot; S/PDIF card (playback and capture), both I2S capture
  cards and the loopback card appear; `gpioinfo` shows every line name.
  `txclk_osc`/`txclk_48k` are held by the clock mux ("select"), `out_bypass`
  and `ox2_from_tx` by audiohub.
- Clock mux, real overlay: a 44.1 kHz stream sets the routing register to
  `0x5` (oscillators, CR45), and 48 kHz to `0xD` (CR49). Both then stall
  with EIO as expected, since no oscillator is fitted; the board stays up,
  and reloading the PL recovers.
- Clock mux, no-board overlay: 44.1 kHz plays on the MMCM (6 s tone in
  6.02 s); 48 kHz fails in `hw_params` (-22).
- AirPlay from an iPhone: detected as `airplay` at 44.1 kHz and routed by
  `alsaloop` (output period IRQs at 12.5/s). Before the metadata check a
  stopped phone left the source active (session open, loopback still
  RUNNING); now a pause goes idle within 3 s and a resume picks AirPlay
  again.
- Network-player path: a tone played into loopback subdevice 0 is detected
  as `airplay`, routed by `alsaloop` (output period IRQs counting), and the
  output goes idle 3 s after it stops.
- UPnP: SOAP `SetAVTransportURI` + `Play` from the host; gmrender plays it
  into the loopback, audiohub routes it as `upnp`, and the output goes idle
  when the track ends. From a phone app: plays as `upnp` at 44.1 kHz, and a
  pause goes idle within 2 s (gmrender reports `PAUSED_PLAYBACK`).
- I2S capture with no source fails with EIO after about 0.6 s; audiohub's
  probes treat that as "no source".
- S/PDIF capture with no source used to hang the board. Cause, caught with
  the lockup detectors below: `xlnx_spdif_trigger` slept up to 40 ms waiting
  for channel status, under the PCM spinlock ("BUG: scheduling while
  atomic", then an oops and a hang).
  `0002-xlnx_spdif-detect-rx-stream-in-prepare.patch` moves the wait to
  `.prepare`. Capture with no source now fails cleanly with EIO, and the
  board stays up.
  Still to check with a real source: with no input the receiver raises its
  channel-status interrupt once per attempt anyway, so the "no stream"
  test passes when it shouldn't.

With the audio board fitted (2026-12-18), after reworking the oscillators
(fitted swapped, one rotated and replaced) and soldering a forgotten J1
pin 33 (S_SPDIF):
- All seven rates play on the oscillators: 7 s of audio takes 7.006 s at
  44.1 kHz (X2, `0x5`) and 7.000 s at 48 kHz (X1, `0xD`). A 440 Hz tone
  has the same pitch at both.
- OX2 into the amplifier: test tone and AirPlay music play clean.
- The six verification files play through `mdac-play` with the hardware
  at each file's own format and rate.
- One dead oscillator stalls both rate families: the glitch-free clock muxes
  can't switch away from it (aplay EIO after about 1.25 s at every rate).

USB interface (XMOS, SkySong) on H1, 2026-12-19, after soldering a
forgotten J1 pin 31 (I_SPDIF):
- Its S/PDIF (3.3 V logic on H1 pin 1) runs at the PC's rate, 44.1k-192k,
  and also when idle. The bypass carries it to O_SPDIF unchanged (192k
  checked on the scope: 81 ns cells).
- The amplifier locks through the bypass at 44.1k-96k on optical and coax.
  192k breaks up on optical (OX2 doesn't lock, OX1 stutters) and on coax at
  0.4 Vpp through a plain audio RCA cable, also from the PL's own TX: the
  link, not the source. U6 340 -> 170 ohm raises the coax level into
  75 ohm from 0.40 to about 0.66 Vpp: 192k then plays clean on coax
  (optical still breaks up at 192k and sometimes at 88.2k).
- Coax J3, schematic error: SLEEVE (pin 1) was unconnected and the
  transformer return went to SHUNT (pin 3), which stays on TIP with a plug
  in, so the secondary was shorted. Bodge: J3 pin 3 lifted from the U3 pin
  3 / U5 net, J3 pin 1 wired to it. For a respin: SLEEVE to U3 pin 3 / U5,
  SHUNT unconnected.

Debugging aids in `audio-board.cfg`: SysRq over the serial console, the
soft-lockup, buddy hard-lockup and hung-task detectors (all panic), and a
reboot 10 s after a panic, so a hang reboots the board by itself.

### LCD design (branch `fpga-overlay`)

Checked on the board: bitstream + overlay load and unload; S/PDIF card
registers (`hw:0`); LCD shows the colour-bar frame; RGB LED via
`gpiochip1` (`ledB`/`ledG`/`ledR`); AXI IIC bus at 20 kHz; S/PDIF playback
(`aplay -D hw:0,0` of a 6 s 44.1 kHz tone runs in 6.0 s, formatter period
IRQs counting, rc=0).

S/PDIF needs these fixes, all in this tree:
- `&afi0` in `pl-custom.dtsi` gets the `xlnx,zynq-afi-fpga` compatible so
  `zynq-afi.c` binds and sets HP0 to 32 bits.
- `linux-xlnx/0001-xlnx_spdif-clear-fifo-flush.patch`: the driver sets the
  core's FIFO-flush bit at stream start and never clears it. The bit is not
  self-clearing, so `s_axis_tready` stays low and playback stalls after the
  first burst. The patch pulses it.
- `linux-xlnx/0002-xlnx_spdif-detect-rx-stream-in-prepare.patch`: the RX
  stream detection slept in `.trigger` (atomic) and hung the board; it now
  runs in `.prepare`.
- `linux-xlnx/0003-xlnx_pl_snd_card-spdif-family-clock.patch`: the card asks
  for the rate family's base clock (see "Audio clock" above).

Open:
- LCD branch only: touch (FT5336 at `0x38`) never acknowledges; it needs
  2.2–4.7 kΩ pull-ups on SCL/SDA.
- Ethernet (`enx000a35001e53`): `meta-user/recipes-core/init-ifupdown`
  installs an `/etc/network/interfaces` whose `en*` stanza runs `udhcpc -b`
  instead of ifupdown's `udhcpc -n`, which gave up after 3 discovers while
  the gigabit link was still coming up. `project-spec/configs/init-ifupdown/`
  can't be used for this: `petalinux-build` regenerates that file. The
  recipe is in `SIGGEN_UNLOCKED_RECIPES` (`meta-user/conf/petalinuxbsp.conf`),
  or the eSDK's locked signatures take the stock package from sstate. A
  rootfs built before this boots with no IPv4 address.
- `sudo reboot` once left the board silent (no console output, no ping)
  until a power-cycle; not reproduced or explained yet.

## SD card

| Partition | Contents |
|---|---|
| p1, FAT32 | `BOOT.BIN`, `boot.scr`, `image.ub` (kernel + `system.dtb`) |
| p2, ext4 | rootfs (`root=/dev/mmcblk0p2`) |

Updating a card from `images/linux/`: copy `BOOT.BIN`, `boot.scr` and
`image.ub` to p1, then either write `rootfs.ext4` to p2 or extract
`rootfs.tar.gz` into it. The rootfs is what carries the overlay firmware and
`fpgautil`, so both partitions have to come from the same build.

Planned: boot firmware and a recovery system in QSPI, and on the card only
two read-only A/B system slots and a data partition, with signed RAUC updates
over SSH (`docs/ab-update-spec.md`).
