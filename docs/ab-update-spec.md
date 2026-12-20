# A/B updates and a read-only root (specification)

Status: being implemented on branch `ab-update` (AudioOne). Decided 2026-12-20:
A/B with RAUC, one-time reflash accepted, updates delivered over SSH, the
signing key on the PC only, boot firmware and a recovery system in QSPI.

## Goals

- A power cut at any time, the normal way to switch an audio box off,
  never damages the system: the root filesystem is never written while
  running.
- An update is all or nothing. If it is interrupted, or the new system
  doesn't come up, the board boots the previous system by itself.
- Kernel, FPGA bitstream and overlay, kernel patches and userspace always
  come from the same build, so they can't mismatch.
- Settings and keys that must survive an update survive it.

- The SD card is replaceable: the board boots from QSPI, and a blank or
  broken card is rebuilt over the network from a recovery system in QSPI,
  without a card reader.

Not goals: routine updates of the boot firmware (FSBL, U-Boot), delta
updates, the board fetching updates itself, a web upload. Any of these can
come later.

## The board today

| | |
|---|---|
| SD card | 64 GB: `p1` FAT 1.1 GB (BOOT.BIN, boot.scr, image.ub), `p2` ext4 57 GB root, 884 MB used |
| Root | `ro` on the kernel command line, remounted read-write by `checkroot.sh` |
| BOOT.BIN | FSBL + U-Boot + U-Boot's DT. The bitstream is not in it: the audio-fpga overlay in `/lib/firmware` loads it |
| Boot mode | SD (boot-mode jumper) |
| QSPI | W25Q128, 16 MB, unused. PetaLinux default partitions: `qspi-boot` 5 MB, `qspi-kernel` 10.5 MB, `qspi-bootenv` 128 KB |
| U-Boot environment | not persistent |
| K1 key | in the base device tree as a gpio-key |
| Logs | already in RAM (`/var/log` → `/var/volatile`) |
| Watchdog | Zynq SWDT `f8005000.watchdog`, `/usr/sbin/watchdog` runs |
| Clock | no RTC: the clock starts at the image date (2018) until chrony syncs |
| Updates | rpm installs and a hand-copied `image.ub`, from scripts the user runs with sudo |

Written at runtime, outside `/var/volatile`, `/tmp` and `/home`:
`/var/lib/alsa/asound.state`, `/var/lib/urandom/random-seed`,
`/var/lib/dbus/machine-id`, `/var/lib/chrony/drift`, `/var/lib/nfs/*`,
`/etc/ssh/ssh_host_*` (made at first boot), `/etc/passwd`, `/etc/shadow`,
`/etc/group`, `/root/.cache/gstreamer-1.0`.

## QSPI layout

The board boots from QSPI (boot-mode jumper moved from SD to QSPI once).
New partition table (`mtdparts`, replacing PetaLinux's default):

| Offset | Size | Name | Contents | Written |
|---|---|---|---|---|
| 0x000000 | 1.5 MB | `boot` | BOOT.BIN, golden: FSBL + U-Boot + its DT (1.2 MB today) | at migration; afterwards only by hand, rarely |
| 0x180000 | 1.5 MB | `boot-spare` | reserved for a second BOOT.BIN (see Boot firmware) | not used for now |
| 0x300000 | 64 KB | `env` | U-Boot environment, copy 1 | U-Boot and `fw_setenv` |
| 0x310000 | 64 KB | `env-redund` | U-Boot environment, copy 2 | the same |
| 0x320000 | 64 KB | `bootscr` | boot script (slot choice, K1, recovery) | with the boot firmware |
| 0x330000 | ~12.8 MB | `recovery` | recovery FIT image: kernel + DT + initramfs | rarely, from a running system |

QSPI is written only in these cases, never during normal operation except
for the environment (a few bytes per boot, spread over two erase blocks).

## Card layout

MBR, three primary partitions, written once (see Migration). No FAT
partition: the boot firmware is in QSPI.

| Part | Size | Type | Contents | Written by |
|---|---|---|---|---|
| `p1` rootfs.0 (slot A) | 3 GB | ext4 | a whole system: root, `/boot/image.ub`, `/lib/firmware/xilinx/audio-fpga` | RAUC |
| `p2` rootfs.1 (slot B) | 3 GB | ext4 | the same | RAUC |
| `p3` data | rest (~51 GB) | ext4 | persistent state, `/home` | the running system |

3 GB per slot leaves room to grow (the root uses 1.2 GB today). Slots are
mounted read-only and are only ever written by `rauc install`, into the slot
that isn't running.

## What is in a slot

The image root, with the kernel FIT image (`image.ub`: kernel and device
tree) in `/boot` and the PL bitstream and overlay where they are now. A slot
is therefore one consistent build: kernel patches 0001-0006, device tree,
bitstream, overlay and every package.

BOOT.BIN, the boot script and the recovery image live in QSPI and are not
part of a bundle (see Boot firmware).

## Boot flow

The BootROM loads BOOT.BIN from QSPI; U-Boot runs the boot script from
`bootscr`. U-Boot's environment is in QSPI, redundant (two 64 KB copies, one
per erase block), so a power cut while it is being written can't lose it.
Linux reads and writes it with `fw_printenv` / `fw_setenv` (libubootenv,
`/etc/fw_env.config` → the `env` and `env-redund` mtd partitions), which is
what RAUC uses.

Variables, as in RAUC's U-Boot integration:

- `BOOT_ORDER`: the slots to try, in order, e.g. `A B`.
- `BOOT_A_LEFT`, `BOOT_B_LEFT`: tries left per slot, 3 when it is set.

Boot script (replacing the PetaLinux default):

1. K1 held at power-on: boot the recovery image from QSPI.
2. For each slot in `BOOT_ORDER` with tries left: decrement its counter,
   `saveenv`, `ext4load mmc 0:<1|2> 0x10000000 /boot/image.ub`, and boot it
   with `root=/dev/mmcblk0p<1|2> ro rootwait rauc.slot=<A|B> panic=5`.
3. No slot with tries left, no SD card, or no loadable `image.ub` on
   either slot: reset both counters to 3 (so the next power-on tries the
   slots again) and boot the recovery image.

Linux side:

- A kernel panic reboots after 5 s (`panic=5`). A hang is caught by the
  hardware watchdog. Either way the counter is already decremented, so
  three bad boots move to the other slot.
- `rauc-mark-good` (init script, last in the runlevel) waits up to 120 s
  for a working audio system, then runs `rauc status mark-good`, which
  resets the slot's counter. Checks:
  - the S/PDIF sound card exists (the overlay loaded the bitstream);
  - audiohub runs and `/run/audiohub.json` is fresh;
  - gmrender answers on its UPnP port;
  - `/run/spdifmon.json` is fresh.

  If any check fails, it logs which and does not mark the slot good. On a
  slot RAUC installed that has never passed (a trial boot: its install
  timestamp and checksum differ from `/data/rauc/proven.<A|B>`) it then
  reboots, so three failed trial boots fall back to the other slot. A slot
  that passed before, or one the recovery wrote, stays up: the fault isn't
  the update's, and rebooting would only loop.

## Boot firmware

BOOT.BIN at QSPI offset 0 is the golden copy: written at migration, after
that only by hand, which a U-Boot change needs perhaps once a year:
`tools/qspi-boot.sh BOOT.BIN` from the PC, which checks the image, writes
it with `flashcp` and reads it back.

The Zynq BootROM, when the image header at offset 0 is invalid, searches
forward in 32 KB steps for the next valid header. `boot-spare` keeps room
for a second copy, either as a fallback for an interrupted write or, with
the FSBL choosing through the MULTIBOOT register, as an A/B pair. Neither is
worth the work for such rare changes. The room is reserved so that the
layout needn't change if that ever becomes worth it.

The final recovery, if QSPI is ever unbootable: move the boot-mode jumper
back to SD and boot from a card that has BOOT.BIN on a FAT partition, as
today.

## Recovery system

A small Linux in QSPI `recovery`, which needs neither the SD card nor the
PL:

- FIT image (`audioone-recovery.ub`, recipe `audioone-recovery`): the same
  kernel as the slots, the board's device tree, and an initramfs
  (`audioone-recovery-image`: busybox, dropbear SSH with the PC's public
  key, `sfdisk`, `mke2fs`, `e2fsck`, `fw_setenv`).
- No RAUC in recovery (it would need glib, OpenSSL and a D-Bus daemon): the
  PC verifies the bundle's signature with the build's `rauc-native` and
  sends the root image over SSH.
- Starts DHCP and SSH and blinks `usr-led1` (a PS LED: the RGB LED and the
  TFT are behind the PL, which recovery doesn't load).
- Never touches the SD card by itself.

From the PC, `tools/ab-update.sh --recover BUNDLE`:

1. Verifies the bundle and extracts its root image (on the PC).
2. Partitions the card as in Card layout, after showing the card and
   asking for confirmation.
3. Writes the root image to slot A and to slot B (gzip over SSH), checks
   both with `e2fsck -n`.
4. Creates `/data`, restores the SSH host keys and `authorized_keys` that
   the PC keeps from the migration (`~/.config/audioone/board/`).
5. Sets `BOOT_ORDER=A B` with fresh counters and reboots into slot A.

Entry: K1 held at power-on, both slots out of tries, or no usable card. The
recovery image itself is updated with `tools/qspi-recovery.sh IMAGE`, from a
running slot: written, read back and checked. While it is being written
there is no recovery (see Risks), but the slots boot as usual.

## Read-only root and persistent data

The root is mounted read-only and stays so: `checkroot.sh` no longer
remounts it, and fstab says `ro`. Runtime writes go elsewhere:

| What | Where |
|---|---|
| logs, `/tmp`, pid files, `/var/lib/nfs` | tmpfs (already, or added to the volatiles) |
| SSH host keys | `/data/ssh/`, sshd `HostKey` lines point there; made at first boot if missing |
| ALSA state, random seed, chrony drift, machine-id | `/data/var/lib/...`, bind-mounted over the read-only paths at boot |
| `/home` | `/data/home` |
| GStreamer registry | `/run` (`GST_REGISTRY`): rebuilt each boot. Measure the start-up cost; if it matters, `/data/cache/<slot>/` |
| passwords, users, groups | in the image. PetaLinux's "change at first login" can't work on a read-only root, so the image carries petalinux's password hash, taken from the board at migration and kept on the PC (`~/.config/audioone/board/petalinux.hash`, class `audioone-users`). Changing a password means a new image (no `/etc` overlay) |
| sudo rules | in the image (`/etc/sudoers.d/bringup`, the bring-up rule kept permanently) |
| configuration (`/etc/audiohub.conf`, `nowplaying.conf`, ...) | in the image. A setting made on the board goes to `/data/etc/<name>`, read after the image's copy: so far only the touch calibration (`nowplaying --calibrate`) |

No overlayfs on `/etc`: every writable path is listed above, so an update
can't be shadowed by a stale copy on `/data`.

## Bundles

- Built on the PC by a bundle recipe (`audioone-bundle`, meta-rauc's
  `bundle.bbclass`) from the image's ext4.
- Format `verity` (dm-verity over a squashfs): the board checks the
  signature once, then every block as it reads it. The kernel needs
  `CONFIG_SQUASHFS`, `CONFIG_BLK_DEV_LOOP`, `CONFIG_DM_VERITY` and SHA-256.
  Add them to a kernel `.cfg` fragment like `tft.cfg`.
- Expected size: about 300 MB (the root compresses to 286 MB today).
- `compatible=AudioOne-zturn7010`: RAUC refuses a bundle built for anything
  else.

### Signing

- An own CA and signing key, made once on the PC. The private key never
  goes into git or onto the board (proposed: `~/.config/audioone/rauc/`;
  the user to confirm where). The image carries only the CA certificate
  (`/etc/rauc/ca.cert.pem`).
- The board has no RTC and boots in 2018 until chrony syncs. Certificates
  must be valid from 2018 or earlier, or the keyring must use the bundle's
  signing time (`use-bundle-signing-time=true`), or a bundle installed
  before time sync fails as "certificate not yet valid".

## Updating over SSH

From the PC, `tools/ab-update.sh BUNDLE`:

1. Copies the bundle to `~petalinux/update/` (`scp`; `/home` is on `/data`).
2. Runs `sudo rauc install ~/update/<bundle>` in the user's terminal
   (`ssh -t`), or through a sudoers rule limited to that one command if the
   user wants it unattended.
3. Reboots the board, waits for it, and prints `rauc status`. It succeeds
   only if the board runs the new slot and has marked it good.
4. Deletes the bundle.

`rauc install` writes only the inactive slot; the running system is
untouched until the reboot. Going back by hand: `rauc status mark-active
other`, then reboot.

## Developer mode

For quick experiments (single rpm installs, as now), `audioone-dev rw`
remounts the running slot read-write and writes a `/data/dev-mode` marker.
audiolib and `rauc status` show that the system is modified. Such changes
live only in that slot: the next bundle doesn't carry them, by design.
`audioone-dev ro` remounts read-only again.

## Migration (one-time)

1. Copy off the board to `~/.config/audioone/board/` on the PC:
   - `/etc/ssh/ssh_host_*`, so the host key doesn't change;
   - `~petalinux/.ssh/authorized_keys`;
   - `~petalinux/bringup` (the test scripts) and anything else in `/home`
     worth keeping (86 MB).
2. Still booted from SD as today: write the new BOOT.BIN, the boot script
   and the recovery image to QSPI, and read them back. Nothing changes yet,
   because the jumper still selects SD.
3. Power off, move the boot-mode jumper to QSPI, hold K1 at power-on: the
   board comes up in recovery from QSPI. This is the test of QSPI boot and
   of recovery; if it fails, the jumper goes back to SD and the board is as
   before.
4. `tools/ab-update.sh --recover BUNDLE` repartitions the card, fills both
   slots and `/data`, and reboots into slot A. No card reader needed.
5. Check boot, audio and mark-good, then run the tests below.

## Acceptance tests

1. Update A → B: the board boots B, marks it good, and plays bit-perfect
   (gmrtest).
2. Power cut during `rauc install`: A still boots; a repeated install
   succeeds.
3. A bundle whose audiohub doesn't start: three boots, then back on the old
   slot, which is still marked good.
4. A bundle whose kernel panics at boot: same.
5. A bundle signed with another key, or with another `compatible`: refused,
   nothing written.
6. Power cut during playback, 10 times: boots clean every time, no fsck
   repairs on the slots.
7. `/data` survives an update: SSH host key unchanged, ALSA state and home
   kept.
8. Install before time sync (clock still in 2018): accepted.
9. Board powered on with no SD card: boots into recovery.
10. K1 held at power-on: recovery; a blank card is rebuilt with `--recover`
    and boots.
11. Both slots broken: after 3 tries each, recovery.
12. Power cut while the environment is written (a boot counter): the next
    boot reads the other copy.

## Risks and open points

- **BOOT.BIN in QSPI is a single copy.** A bad write means the SD jumper
  fallback. It changes rarely and is written by hand and read back, never
  from a bundle.
- **The recovery image is a single copy too.** An interrupted write leaves
  no recovery until it is rewritten from a running slot; the slots still
  boot. (A fallback copy doesn't fit in 16 MB.)
- **Boot-mode jumpers (checked 2026-12-20):** JP1 and JP2 both closed =
  QSPI; the factory setting boots from SD. The Zynq samples the boot-mode
  pins at power-on reset only: after moving a jumper, cut the power; the
  reset button keeps the old mode. `devmem 0xF800025C` reads 1 for QSPI,
  5 for SD. QSPI boot works with the IO cape fitted.
- **U-Boot environment written from Linux:** never create it from a blank
  flash with `fw_setenv` (libubootenv's default env lacks what U-Boot sets
  at run time: `scriptaddr`, `script_offset_f`, QSPI-first `boot_targets`;
  the board stops at the U-Boot prompt). Blank is fine: U-Boot starts on
  its built-in default and the boot script's own defaults.
- **U-Boot for QSPI boot:** `CONFIG_ENV_IS_IN_SPI_FLASH`,
  `CONFIG_SYS_REDUNDAND_ENVIRONMENT`, the offsets above in U-Boot and in
  `fw_env.config`, and the boot script's offset (`CONFIG_BOOT_SCRIPT_OFFSET`,
  0x9C0000 today).
- **QSPI wear:** only the environment is written regularly, a few times
  per boot, alternating between two blocks (NOR flash, 100k erase cycles).
- **SD card wear:** with the root read-only, only `/data` and the rare
  install write to the card.
- **Bundle install time:** about 3 GB written to the SD per update (the
  whole slot); a few minutes.
