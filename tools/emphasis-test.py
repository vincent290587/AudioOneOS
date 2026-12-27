#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Does the DAC undo CD pre-emphasis when S/PDIF tells it to?

    python3 emphasis-test.py FILE.wav on|off      on the board, nothing playing

Plays a 16-bit 44.1 kHz stereo WAV straight to the S/PDIF output, announced
with (on) or without (off) 50/15 us pre-emphasis in the channel status. The
samples are the same either way. The driver writes the channel status when a
stream is set up and the hardware takes it when the stream starts: this
changes it in between. The next stream gets the normal one again.

FILE "silence" plays 5 s of nothing, to see what is announced."""
import json
import subprocess
import sys
import threading
import time
import wave

REG = 0x43C2012C            # audio formatter (0x43C20000), MM2S, channel status word 0
PLAIN, EMPHASIS = 0x00000004, 0x0000000C        # copying permitted, 44.1 kHz; bit 3: 50/15 us
PCM = ["aplay", "-q", "-D", "plughw:CARD=xlnxspdifsndcar,DEV=0", "-t", "raw",
       "-f", "S16_LE", "-r", "44100", "-c", "2", "-"]


def devmem(*value):
    r = subprocess.run(["sudo", "-n", "/sbin/devmem", hex(REG), "32", *map(hex, value)],
                       capture_output=True, text=True, check=True)
    return int(r.stdout, 16) if r.stdout.strip() else None


def main():
    if len(sys.argv) != 3 or sys.argv[2] not in ("on", "off"):
        sys.exit(__doc__)
    if sys.argv[1] == "silence":
        data = bytes(44100 * 4 * 5)
    else:
        with wave.open(sys.argv[1]) as w:
            if (w.getframerate(), w.getnchannels(), w.getsampwidth()) != (44100, 2, 2):
                sys.exit("16-bit 44.1 kHz stereo only")
            data = w.readframes(w.getnframes())
    with open("/run/audiohub.json") as f:
        if json.load(f).get("current"):
            sys.exit("the output is in use: stop playback first")
    p = subprocess.Popen(PCM, stdin=subprocess.PIPE)
    try:
        time.sleep(1)               # opened and set up, waiting for its first samples
        if p.poll() is not None:
            sys.exit("the output can't be opened")
        found = devmem()
        if found != PLAIN:
            sys.exit("unexpected channel status %#010x: nothing changed" % found)
        if sys.argv[2] == "on":
            devmem(EMPHASIS)
        print("announced:", "pre-emphasis" if devmem() == EMPHASIS else "no pre-emphasis", flush=True)
        t = threading.Thread(target=lambda: (p.stdin.write(data), p.stdin.close()), daemon=True)
        t.start()
        p.wait()
    except KeyboardInterrupt:
        pass
    finally:
        p.terminate()


if __name__ == "__main__":
    main()
