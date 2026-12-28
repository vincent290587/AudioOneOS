#!/usr/bin/env python3
"""Read the TV's EDID with the SiI9022A's own DDC master, never through the
pass-through that blocks I2C0. Run with sudo, starting with the HDMI cable out.
It stops tvscreen, with the caretaker on hold, and starts it again at the end."""
import ctypes
import fcntl
import os
import struct
import subprocess
import sys
import time

CHIP, LM75 = 0x3B, 0x49
OUT = "/tmp/edid.bin"


class Msg(ctypes.Structure):
    _fields_ = [("addr", ctypes.c_uint16), ("flags", ctypes.c_uint16),
                ("len", ctypes.c_uint16), ("buf", ctypes.c_void_p)]


class Rdwr(ctypes.Structure):
    _fields_ = [("msgs", ctypes.c_void_p), ("n", ctypes.c_uint32)]


class Bus:
    def __init__(self, dev="/dev/i2c-0"):
        self.fd = os.open(dev, os.O_RDWR)

    def xfer(self, addr, out, n=0):
        w = ctypes.create_string_buffer(bytes(out), len(out))
        r = ctypes.create_string_buffer(max(n, 1))
        m = (Msg * 2)(Msg(addr, 0, len(out), ctypes.addressof(w)),
                      Msg(addr, 1, n, ctypes.addressof(r)))
        fcntl.ioctl(self.fd, 0x0707, Rdwr(ctypes.addressof(m), 2 if n else 1))
        return r.raw[:n]


class Chip:
    def __init__(self, bus):
        self.bus = bus

    def rd(self, reg):
        return self.bus.xfer(CHIP, [reg], 1)[0]

    def wr(self, reg, v):
        self.bus.xfer(CHIP, [reg, v])

    # the chip's internal registers, first page, through the indexed access
    def ird(self, reg):
        self.wr(0xBC, 1)
        self.wr(0xBD, reg)
        return self.rd(0xBE)

    def iwr(self, reg, v):
        self.wr(0xBC, 1)
        self.wr(0xBD, reg)
        self.wr(0xBE, v)

    def dump(self):
        return " ".join("%02x=%02x" % (r, self.ird(r)) for r in range(0xEC, 0xF7))

    def command(self, c):
        self.iwr(0xF3, self.ird(0xF3) & 0xF0 | c)

    def master(self, offset, n=128):
        """n bytes of the EDID through the DDC master and its 16 byte FIFO."""
        self.command(0x0F)              # abort
        self.command(0x09)              # clear the FIFO
        for reg, v in ((0xED, 0xA0), (0xEE, 0), (0xEF, offset), (0xF0, n), (0xF1, 0)):
            self.iwr(reg, v)
        self.command(0x02)              # sequential read
        got, end = b"", time.monotonic() + 2
        while len(got) < n and time.monotonic() < end:
            st = self.ird(0xF2)
            if st & 0x60:
                self.command(0x0F)
                raise OSError("DDC master: status %02x (%s)" % (
                    st, "line held low" if st & 0x40 else "no answer"))
            if not st & 0x04:
                got += bytes([self.ird(0xF4)])
        if len(got) < n:
            raise OSError("DDC master: %d of %d bytes, status %02x" % (len(got), n, self.ird(0xF2)))
        return got

    # the same by hand, line by line
    def lines(self, sda, scl):
        self.iwr(0xEC, self.man | 0x80 | sda << 5 | scl << 4)

    def bit(self, b=1):
        self.lines(b, 0)
        self.lines(b, 1)
        v = self.ird(0xEC) >> 1 & 1
        self.lines(b, 0)
        return v

    def byte(self, v=0xFF, ack=1):
        r = 0
        for i in range(7, -1, -1):
            r = r << 1 | self.bit(v >> i & 1)
        return r, self.bit(ack)

    def start(self):
        for sda, scl in ((1, 0), (1, 1), (0, 1), (0, 0)):
            self.lines(sda, scl)

    def by_hand(self, offset, n=128):
        self.man = self.ird(0xEC) & 0x4C
        try:
            for v in (0xA0, offset, 0xA1):
                if v != offset:
                    self.start()
                if self.byte(v)[1]:
                    raise OSError("by hand: no answer to %02x" % v)
            return bytes(self.byte(0xFF, 1 if i == n - 1 else 0)[0] for i in range(n))
        finally:
            for sda, scl in ((0, 0), (0, 1), (1, 1)):
                self.lines(sda, scl)
            self.iwr(0xEC, self.man)


def good(b):
    return len(b) == 128 and sum(b) % 256 == 0


def read_all(c):
    print("chip", " ".join("%02x" % c.rd(r) for r in (0x1B, 0x1C, 0x1D)),
          "| system %02x power %02x hot-plug %02x" % (c.rd(0x1A), c.rd(0x1E), c.rd(0x3D)))
    print("DDC registers:", c.dump())
    power = c.rd(0x1E)
    edid = b""
    try:
        for p in dict.fromkeys((power, power & ~3)):
            c.wr(0x1E, p)
            time.sleep(0.02)
            for how in (c.master, c.by_hand):
                t = time.monotonic()
                try:
                    b = how(0)
                except OSError as e:
                    if e.errno:         # the bus itself
                        raise
                    print("power %02x: %s" % (p, e))
                    continue
                print("power %02x, %s: %.2f s, %s" % (
                    p, how.__name__, time.monotonic() - t, "checksum right" if good(b) else "WRONG"))
                print(b.hex())
                if good(b):
                    if b[:8] != b"\0\xff\xff\xff\xff\xff\xff\0":
                        print("but not an EDID")
                        continue
                    edid = b
                    if b[126]:
                        x = how(128)
                        print("second half:", "checksum right" if good(x) else "WRONG")
                        print(x.hex())
                        edid += x
                    return edid
    finally:
        c.wr(0x1E, power)
        print("DDC registers:", c.dump())
    return edid


def service(name, what):
    subprocess.run(["/etc/init.d/" + name, what], stdout=subprocess.DEVNULL)


def main():
    c = Chip(Bus())
    try:
        c.rd(0x1B)
    except OSError as e:
        sys.exit("the bus is stuck (%s): reboot with the HDMI cable out first" % e)
    if c.rd(0x3D) & 4:
        sys.exit("take the HDMI cable out first, then start again")
    print("stopping the TV page for the test")
    subprocess.run(["caretaker", "hold", "60"], check=True, stdout=subprocess.DEVNULL)
    time.sleep(3)
    service("tvscreen", "stop")
    try:
        print("\n>>> TV on, then plug the HDMI cable in now (3 minutes)", flush=True)
        end = time.monotonic() + 180
        while not c.rd(0x3D) & 4:
            if time.monotonic() > end:
                sys.exit("no TV seen")
            time.sleep(0.3)
        print("TV seen", flush=True)
        time.sleep(2)
        try:
            edid = read_all(c)
            if edid:
                with open(OUT, "wb") as f:
                    f.write(edid)
            print("\n*** THE TV'S LIST WAS READ ***" if edid else "\n*** not read ***")
            c.bus.xfer(LM75, [0], 2)
            print("the bus still works")
        except OSError as e:
            print("\n*** the bus failed: %s ***" % e)
            return
        print("\n>>> take the HDMI cable out again", flush=True)
        while c.rd(0x3D) & 4:           # with it in, the page would block the bus
            time.sleep(0.3)
        time.sleep(1)
    finally:
        service("tvscreen", "start")
        subprocess.run(["caretaker", "hold", "0"], stdout=subprocess.DEVNULL)
        print("the TV page runs again; done")


if __name__ == "__main__":
    main()
