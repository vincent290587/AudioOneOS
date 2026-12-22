"""Test signals and the wire hash of audio_fpga's spdif_mon, stdlib only.

Samples are flat lists of signed ints, L R L R ... The noise is quiet
(-40 dBFS peak by default) so a run doesn't shout through the speakers; its
sign bits still exercise the top bits of the word."""
import array
import random
import struct
import subprocess

M32 = 0xFFFFFFFF
M64 = (1 << 64) - 1


def fmix32(h):
    h ^= h >> 16
    h = (h * 0x85EBCA6B) & M32
    h ^= h >> 13
    h = (h * 0xC2B2AE35) & M32
    return h ^ (h >> 16)


def wire_hash(samples, bits):
    """(sum mod 2^64, non-zero count) spdif_mon adds up for these samples."""
    acc = nz = 0
    shift = 24 - bits
    for i, s in enumerate(samples):
        if s:
            acc += fmix32((s << shift) & 0xFFFFFF | (i & 1) << 24)
            nz += 1
    return acc & M64, nz


def noise(seed, seconds, rate, bits, level=0.01):
    """White noise, never zero, so every sample counts, first and last too."""
    peak = max(2, int(level * (1 << (bits - 1))))
    r = random.Random(seed)
    return [r.randrange(1, peak) * (1 if r.random() < .5 else -1)
            for _ in range(int(seconds * rate) * 2)]


def alter(samples, at=None):
    """A copy with one sample one LSB off."""
    out = list(samples)
    i = len(out) // 2 if at is None else at
    out[i] += 1 if out[i] != -1 else -1
    return out


def dop(seconds):
    """DSD64 silence (0x69 idle pattern) as DoP: 24-bit, 176.4 kHz."""
    out = []
    for f in range(int(seconds * 176400)):
        w = (0xFA if f & 1 else 0x05) << 16 | 0x6969
        w = w - (1 << 24) if w & 0x800000 else w
        out += [w, w]
    return out


def wav(samples, rate, bits):
    if bits == 16:
        data = array.array("h", samples).tobytes()
    else:
        b = array.array("i", samples).tobytes()
        data = bytearray(len(samples) * 3)
        for k in range(3):
            data[k::3] = b[k::4]
        data = bytes(data)
    n = bits // 8
    return (b"RIFF" + struct.pack("<I", 36 + len(data)) + b"WAVEfmt " +
            struct.pack("<IHHIIHH", 16, 1, 2, rate, rate * 2 * n, 2 * n, bits) +
            b"data" + struct.pack("<I", len(data)) + data)


def flac(wav_bytes, bits):
    """Encode with ffmpeg, to a real file so STREAMINFO is complete."""
    import os
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        out = os.path.join(d, "x.flac")
        subprocess.run(["ffmpeg", "-v", "error", "-i", "-", "-c:a", "flac",
                        "-sample_fmt", "s16" if bits == 16 else "s32",
                        "-bits_per_raw_sample", str(bits), out],
                       input=wav_bytes, check=True)
        with open(out, "rb") as f:
            return f.read()
