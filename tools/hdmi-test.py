#!/usr/bin/env python3
"""HDMI output of the box: list the screen's modes, show a picture, time it.

    hdmi-test.py                  the screen and its modes
    hdmi-test.py bars [SECONDS]   colour bars, ramps and a one-pixel frame
    hdmi-test.py flip [SECONDS]   two frames in turn, on every vertical blank
    hdmi-test.py remote [SECONDS] colour bars, and what the TV's remote sends
    -m 1280x720@60                another mode than the screen's preferred one

Runs on the box (Python only). The output goes off when it ends. Class Screen
talks to the kernel's display interface (DRM/KMS) itself and can be imported.
"""
import argparse
import ctypes as C
import fcntl
import glob
import mmap
import os
import select
import struct
import sys
import time

DRIVER = "audioone-hdmi"


def _iowr(nr, size):
    return 3 << 30 | size << 16 | ord("d") << 8 | nr


class Screen:
    """The HDMI output. Frames are RGB565, little endian, `pitch` bytes a line."""

    def __init__(self, driver=DRIVER):
        self.fd = None
        for path in sorted(glob.glob("/dev/dri/card*")):
            fd = os.open(path, os.O_RDWR | os.O_CLOEXEC)
            if self._name(fd) == driver:
                self.fd = fd
                break
            os.close(fd)
        if self.fd is None:
            raise OSError("no %s display: old FPGA design, or no kernel driver" % driver)
        self.frames = []
        self.mode = None
        _, crtcs, conns, _ = self._lists(
            0xA0, "<4Q8I", lambda p, n: struct.pack("<4Q8I", *p, *n, 0, 0, 0, 0), 4, 32)
        self.crtc, self.conn = crtcs[0], conns[0]

    @staticmethod
    def _name(fd):
        name = C.create_string_buffer(64)
        # struct drm_version: 3 ints, then (length, pointer) three times
        word = C.sizeof(C.c_void_p)
        fmt = "3i" + ("LP" if word == 4 else "4xLP") + "LPLP"
        buf = bytearray(struct.pack(fmt, 0, 0, 0, 63, C.addressof(name), 0, 0, 0, 0))
        fcntl.ioctl(fd, _iowr(0x00, len(buf)), buf)
        return name.value.decode()

    def _ioctl(self, nr, buf):
        buf = bytearray(buf)
        fcntl.ioctl(self.fd, _iowr(nr, len(buf)), buf)
        return buf

    def _lists(self, nr, fmt, pack, n, at):
        """The GETRESOURCES pattern: ask for the counts, then for the lists."""
        buf = self._ioctl(nr, pack([0] * n, [0] * n))
        counts = struct.unpack_from("<%dI" % n, buf, at)
        arrays = [(C.c_uint32 * max(1, c))() for c in counts]
        buf = self._ioctl(nr, pack([C.addressof(a) for a in arrays], counts))
        return [list(a)[:c] for a, c in zip(arrays, counts)]

    def modes(self):
        """None without a screen, else [(name, Hz, preferred, raw mode)].

        This reads the screen's EDID again, and only the program that shows
        the picture can have that done: after the cable or the TV was away,
        the remote has no address until it does."""
        def ask(modes, count):
            return self._ioctl(0xA7, struct.pack(
                "<4Q12I", 0, C.addressof(modes) if count else 0, 0, 0,
                count, 0, 0, 0, self.conn, 0, 0, 0, 0, 0, 0, 0))
        count = struct.unpack_from("<I", ask(None, 0), 32)[0]
        while True:
            raw = (C.c_char * (68 * max(1, count)))()
            buf = ask(raw, count)
            got = struct.unpack_from("<I", buf, 32)[0]
            if got <= count:
                break
            count = got
        if struct.unpack_from("<I", buf, 60)[0] != 1:       # connection
            return None
        out = []
        for i in range(got):
            m = raw.raw[68 * i:68 * i + 68]
            clock, _, _, _, htot, _, _, _, _, vtot = struct.unpack_from("<I9H", m)
            kind = struct.unpack_from("<I", m, 32)[0]
            out.append((m[36:].split(b"\0")[0].decode(), clock * 1000 / htot / vtot,
                        bool(kind & 8), m))
        return out

    def pick(self, want=None):
        modes = self.modes()
        if modes is None:
            raise OSError("no screen connected")
        if want:
            name, _, hz = want.partition("@")
            modes = [m for m in modes if m[0] == name and (not hz or round(m[1]) == int(hz))]
        if not modes:
            raise OSError("the screen has no mode %s" % want if want else "no usable mode")
        return ([m for m in modes if m[2]] or modes)[0]

    def start(self, want=None, frames=2):
        """Set a mode, black. Returns (width, height, pitch)."""
        self.mode = self.pick(want)
        self.w, self.h = struct.unpack_from("<4xH8xH", self.mode[3])
        for _ in range(frames):
            _, _, _, _, handle, self.pitch, size = struct.unpack(
                "<6IQ", self._ioctl(0xB2, struct.pack("<6IQ", self.h, self.w, 16, 0, 0, 0, 0)))
            fb = struct.unpack_from("<I", self._ioctl(0xB8, struct.pack(
                "<5I4I4I4I4x4Q", 0, self.w, self.h, 0x36314752, 0, handle, 0, 0, 0,
                self.pitch, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0)))[0]
            off = struct.unpack("<2IQ", self._ioctl(0xB3, struct.pack("<2IQ", handle, 0, 0)))[2]
            mem = mmap.mmap(self.fd, size, offset=off)
            mem[:] = bytes(size)
            self.frames.append((fb, mem))
        conn = C.c_uint32(self.conn)
        self._ioctl(0xA2, struct.pack("<Q7I", C.addressof(conn), 1, self.crtc,
                                      self.frames[0][0], 0, 0, 0, 1) + self.mode[3])
        return self.w, self.h, self.pitch

    def flip(self, i, timeout=1.0):
        """Show frame i; returns when it is on, with the blank's time and number."""
        self._ioctl(0xB0, struct.pack("<4IQ", self.crtc, self.frames[i][0], 1, 0, 0))
        if not select.select([self.fd], [], [], timeout)[0]:
            raise TimeoutError("no vertical blank")
        ev = os.read(self.fd, 1024)
        sec, usec, seq = struct.unpack_from("<3I", ev, 16)
        return sec + usec / 1e6, seq

    def close(self):
        os.close(self.fd)


class Remote:
    """The TV's remote (HDMI CEC, /dev/cec0). The box is a playback device
    called AudioOne; the kernel answers the routine questions. It never wakes
    the TV, and claims the picture only when the TV has chosen this input, or
    in claim()."""

    KEYS = {0x00: "ok", 0x01: "up", 0x02: "down", 0x03: "left", 0x04: "right",
            0x0D: "back", 0x44: "play", 0x45: "stop", 0x46: "pause", 0x61: "playpause",
            0x4B: "next", 0x4C: "previous", 0x60: "play"}
    TV, ALL = 0, 15

    def __init__(self, path="/dev/cec0", name="AudioOne"):
        self.fd = os.open(path, os.O_RDWR | os.O_CLOEXEC | os.O_NONBLOCK)
        self.active = False         # the TV shows this input
        fcntl.ioctl(self.fd, 1 << 30 | 4 << 16 | ord("a") << 8 | 9,
                    struct.pack("<I", 0x11))        # initiator and follower
        la = bytearray(92)
        self._ioctl(3, la, 2)
        if la[7]:                                   # left by a killed program
            self._ioctl(4, bytearray(92))
        #        addresses mask version count vendor flags name  types
        struct.pack_into("<4xHBBII15s4B4B4B", la, 0, 0, 5, 1, 0xFFFFFFFF, 0,
                         name.encode(), 4, 0, 0, 0, 3, 0, 0, 0, 0x10, 0, 0, 0)
        self._ioctl(4, la)

    def _ioctl(self, nr, buf, way=3):
        fcntl.ioctl(self.fd, way << 30 | len(buf) << 16 | ord("a") << 8 | nr, buf)
        return buf

    def address(self):
        """(place on the HDMI tree, own CEC address), None while not known."""
        pa = struct.unpack("<H", self._ioctl(1, bytearray(2), 2))[0]
        la = self._ioctl(3, bytearray(92), 2)
        mask = struct.unpack_from("<H", la, 4)[0]
        return (pa, la[0]) if pa != 0xFFFF and mask else None

    def send(self, to, *data):
        """Queue a message; its outcome isn't waited for."""
        at = self.address()
        if not at:
            return False
        msg = bytes([at[1] << 4 | to]) + bytes(data)
        self._ioctl(5, bytearray(struct.pack("<QQIIII16s8x", 0, 0, len(msg), 0, 0, 0, msg)))
        return True

    def claim(self):
        """Say that the picture comes from here; a TV that is on switches over."""
        at = self.address()
        self.active = bool(at) and self.send(self.ALL, 0x82, at[0] >> 8, at[0] & 255)
        return self.active

    def events(self, timeout=0):
        """What came: ("key", name), ("key up", ""), ("chosen", ""): the TV
        switched to this input, ("other", ""): to another one, ("standby", "")."""
        p = select.poll()
        p.register(self.fd, select.POLLIN)
        out, wait = [], timeout
        while p.poll(wait * 1000):
            wait = 0
            try:
                buf = self._ioctl(6, bytearray(struct.pack("<QQIIII16s8x", 0, 0, 0, 1, 0, 0, b"")))
            except OSError:
                break
            n = struct.unpack_from("<I", buf, 16)[0]
            if not buf[49] & 1:             # rx_status: the outcome of a send
                continue
            ev = self._event(bytes(buf[32:32 + n]))
            if ev:
                out.append(ev)
        return out

    def _event(self, m):
        if len(m) < 2:
            return None
        op, rest = m[1], m[2:]
        if op == 0x44 and rest:
            return "key", self.KEYS.get(rest[0], "0x%02x" % rest[0])
        if op == 0x45:
            return "key up", ""
        if op == 0x36:
            self.active = False
            return "standby", ""
        if op == 0x8F:                      # the TV asks: is it on?
            self.send(m[0] >> 4, 0x90, 0)
            return None
        at = self.address()
        if op in (0x86, 0x80, 0x82) and at and len(rest) >= 2:
            new = rest[2:4] if op == 0x80 else rest[:2]
            here = int.from_bytes(new, "big") == at[0]
            self.active = here
            if op == 0x86 and here:
                self.claim()
            return ("chosen" if here else "other"), ""
        if op == 0x85 and self.active:      # who has the picture? we do
            self.claim()
        return None

    def close(self):
        os.close(self.fd)


def rgb(r, g, b):
    return struct.pack("<H", (r >> 3) << 11 | (g >> 2) << 5 | b >> 3)


def picture(w, h, pitch):
    """Upper half: named bars. Then grey, red, green and blue ramps, a frame of
    single white pixels around it all."""
    bars = [(255, 255, 255), (255, 255, 0), (0, 255, 255), (0, 255, 0),
            (255, 0, 255), (255, 0, 0), (0, 0, 255), (0, 0, 0)]
    top = b"".join(rgb(*bars[x * 8 // w]) for x in range(w))
    ramps = [b"".join(rgb(*(v * k for k in on)) for v in (x * 255 // (w - 1) for x in range(w)))
             for on in ((1, 1, 1), (1, 0, 0), (0, 1, 0), (0, 0, 1))]
    white, out = rgb(255, 255, 255), []
    for y in range(h):
        if y in (0, h - 1):
            line = white * w
        else:
            line = top if y < h // 2 else ramps[min(3, (y - h // 2) * 8 // h)]
            line = white + line[2:-2] + white
        out.append(line + bytes(pitch - 2 * w))
    return b"".join(out)


def main():
    a = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    a.add_argument("what", nargs="?", choices=("modes", "bars", "flip", "remote"), default="modes")
    a.add_argument("seconds", nargs="?", type=float, default=10)
    a.add_argument("-m", "--mode")
    a = a.parse_args()
    s = Screen()
    if a.what == "modes":
        modes = s.modes()
        if modes is None:
            sys.exit("no screen connected")
        for name, hz, best, _ in modes:
            print("%-10s %5.2f Hz%s" % (name, hz, "  preferred" if best else ""))
        return
    w, h, pitch = s.start(a.mode)
    print("%dx%d at %.2f Hz" % (w, h, s.mode[1]))
    img = picture(w, h, pitch)
    s.frames[1][1][:len(img)] = img
    if a.what == "bars":
        print("left to right: white yellow cyan green magenta red blue black")
        s.flip(1)
        time.sleep(a.seconds)
    elif a.what == "remote":
        s.flip(1)
        r, end = Remote(), time.time() + a.seconds
        while not r.address() and time.time() < end:
            time.sleep(0.2)
        at = r.address()
        print("CEC: at %x.%x.%x.%x, address %d" % (*(at[0] >> i & 15 for i in (12, 8, 4, 0)), at[1])
              if at else "CEC: no address", flush=True)
        r.claim()
        while time.time() < end:
            for what, name in r.events(0.5):
                print(what, name, flush=True)
            if not r.address():
                s.modes()
        r.close()
    else:
        s.frames[0][1][:len(img)] = img[::-1][:len(img)]
        t0, n0 = s.flip(1)
        i, flips, t, n = 0, 0, t0, n0
        while t - t0 < a.seconds:
            t, n = s.flip(i)
            i ^= 1
            flips += 1
        print("%d flips in %d frames, %.3f Hz" % (flips, n - n0, (n - n0) / (t - t0)))
    for f in glob.glob("/sys/bus/platform/drivers/audioone-hdmi/*/underruns"):
        print("frames cut short:", open(f).read().strip())
    s.close()


if __name__ == "__main__":
    try:
        main()
    except (OSError, KeyboardInterrupt) as e:
        sys.exit(str(e))
