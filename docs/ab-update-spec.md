# A/B updates and a read-only root (specification)

Status: specification only, nothing implemented yet (decided 2026-12-20:
A/B with RAUC, one-time reflash accepted, updates delivered over SSH).

## Goals

- A power cut at any time, the normal way to switch an audio box off,
  never damages the system: the root filesystem is never written while
  running.
- An update is all or nothing. If it is interrupted, or the new system
  doesn't come up, the board boots the previous system by itself.
- Kernel, FPGA bitstream and overlay, kernel patches and userspace always
  come from the same build, so they can't mismatch.
- Settings and keys that must survive an update survive it.

Not goals: updating BOOT.BIN (FSBL, U-Boot) in the field, delta updates,
the board fetching updates itself, a web upload. Any of these can come
later.

## The board today

| | |
|---|---|
| SD card | 64 GB: `p1` FAT 1.1 GB (BOOT.BIN, boot.scr, image.ub), `p2` ext4 57 GB root, 884 MB used |
| Root | `ro` on the kernel command line, remounted read-write by `checkroot.sh` |
| BOOT.BIN | FSBL + U-Boot + U-Boot's DT. The bitstream is not in it: the audio-fpga overlay in `/lib/firmware` loads it |
| U-Boot environment | not persistent. QSPI has a 128 KB `qspi-bootenv` partition (`mtd2`), unused |
| Logs | already in RAM (`/var/log` → `/var/volatile`) |
| Watchdog | Zynq SWDT `f8005000.watchdog`, `/usr/sbin/watchdog` runs |
| Clock | no RTC: the clock starts at the image date (2018) until chrony syncs |
| Updates | rpm installs and a hand-copied `image.ub`, from scripts the user runs with sudo |

Written at runtime, outside `/var/volatile`, `/tmp` and `/home`:
`/var/lib/alsa/asound.state`, `/var/lib/urandom/random-seed`,
`/var/lib/dbus/machine-id`, `/var/lib/chrony/drift`, `/var/lib/nfs/*`,
`/etc/ssh/ssh_host_*` (made at first boot), `/etc/passwd`, `/etc/shadow`,
`/etc/group`, `/root/.cache/gstreamer-1.0`.

## Card layout

MBR, four primary partitions, written once from the PC (`.wic` image,
bmaptool):

| Part | Size | Type | Contents | Written by |
|---|---|---|---|---|
| `p1` boot | 256 MB | FAT | BOOT.BIN, boot.scr | reflash only |
| `p2` rootfs.0 (slot A) | 3 GB | ext4 | a whole system: root, `/boot/image.ub`, `/lib/firmware/xilinx/audio-fpga` | RAUC |
| `p3` rootfs.1 (slot B) | 3 GB | ext4 | the same | RAUC |
| `p4` data | rest (~51 GB) | ext4 | persistent state, `/home` | the running system |

3 GB per slot leaves room to grow (the root uses 1.2 GB today). Slots are
mounted read-only and are only ever written by `rauc install`, into the slot
that isn't running.

## What is in a slot

The image root, with the kernel FIT image (`image.ub`: kernel and device
tree) in `/boot` and the PL bitstream and overlay where they are now. A slot
is therefore one consistent build: kernel patches 0001-0006, device tree,
bitstream, overlay and every package.

BOOT.BIN and boot.scr live on `p1` and are not part of a bundle. They rarely
change; changing them is a manual step (see Risks).

## Boot flow

U-Boot's environment moves to QSPI `qspi-bootenv`, redundant (two 64 KB
copies, one per erase block), so a power cut while it is being written can't
lose it. Linux reads and writes it with `fw_printenv` / `fw_setenv`
(libubootenv, `/etc/fw_env.config` → `/dev/mtd2`), which is what RAUC uses.

Variables, as in RAUC's U-Boot integration:

- `BOOT_ORDER`: the slots to try, in order, e.g. `A B`.
- `BOOT_A_LEFT`, `BOOT_B_LEFT`: tries left per slot, 3 when it is set.

`boot.scr` (replacing the PetaLinux default):

1. For each slot in `BOOT_ORDER` with tries left: decrement its counter,
   `saveenv`, `ext4load mmc 0:<2|3> 0x10000000 /boot/image.ub`, and boot it
   with `root=/dev/mmcblk0p<2|3> ro rootwait rauc.slot=<A|B> panic=5`.
2. If no slot has tries left, reset both counters to 3, then try again from
   step 1 (better than a dead box). The slot that is marked good keeps
   booting.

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

  If any check fails, it logs which and does not mark the slot good.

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
| passwords, users, groups | in the image. Changing a password means a new image (no `/etc` overlay) |
| configuration (`/etc/audiohub.conf`, `nowplaying.conf`, ...) | in the image. A setting the user changes at runtime (for example the touch calibration) goes to `/data/etc/<name>`, read before the image's copy |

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

1. Copies the bundle to `/data/update/` (`scp`).
2. Runs `sudo rauc install /data/update/<bundle>` in the user's terminal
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

## Migration (one-time reflash)

1. Copy off the board:
   - `/etc/ssh/ssh_host_*`, so the host key doesn't change;
   - `~petalinux/.ssh/authorized_keys`;
   - `~petalinux/bringup` (the test scripts) and anything else in `/home`
     worth keeping (86 MB).
2. Build the `.wic` image (slot A filled, slot B empty, `/data` with the
   saved keys and home), and write it to the card on the PC (bmaptool). The
   user moves the card.
3. First boot from slot A; check boot, audio, mark-good.
4. Install the first bundle: it fills slot B and proves the update path.
   Then the tests below.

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

## Risks and open points

- **BOOT.BIN and boot.scr are single copies.** A bad one means taking the
  card out. They change rarely; update them by hand from the PC, never from
  a bundle.
- **QSPI environment:** confirm `mtd2`'s offset and size in U-Boot's
  config, and that nothing else uses that area.
- **U-Boot env redundancy:** needs `CONFIG_SYS_REDUNDAND_ENVIRONMENT` and
  matching offsets in `fw_env.config`.
- **SD card wear:** with the root read-only, only `/data` and the rare
  install write to the card.
- **Bundle install time:** about 3 GB written to the SD per update (the
  whole slot); a few minutes.
