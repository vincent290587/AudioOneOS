"""caretaker: it must repair, never do harm, and write down what happened."""
import gzip
import json
import os
import signal
import subprocess
import sys
import tempfile
import time
import unittest

import common


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = self.tmp.name
        os.environ["CARETAKER_ROOT"] = self.root
        for d in ("run", "proc", "data/rauc", "var/log", "etc/init.d"):
            os.makedirs(os.path.join(self.root, d))
        self.m = common.load("caretaker")
        self.m.log.disabled = True
        self.clock = self.m.time = common.Clock(time, 1000.0)
        self.clock.now = 1.8e9
        self.clock.time = lambda: self.clock.now + self.clock.t
        self.put("proc/cmdline", "root=x rauc.slot=A")
        self.put("proc/uptime", "500 1")
        self.put("proc/meminfo", "MemTotal: 1006592 kB\nMemAvailable: 800000 kB\n")
        self.put("proc/sys/kernel/random/boot_id", "boot1")
        self.put("run/audiohub.json", '{"current": null, "bypass": false}')
        self.ran = []
        self.left = "3"

        def run(cmd, timeout):
            self.ran.append(cmd)
            if cmd[0] == "fw_printenv":
                return True, self.left
            if cmd[0] == "devmem":
                return True, "0x00480000"
            return True, ""
        self.m.run = run

    def tearDown(self):
        os.environ.pop("CARETAKER_ROOT")
        self.tmp.cleanup()

    def put(self, path, text):
        p = os.path.join(self.root, path)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w") as f:
            f.write(text)

    def flush(self, c):
        self.assertTrue(c.book.put(lambda: None, wait=60))

    def events(self):
        try:
            with open(self.root + "/data/log/caretaker/events.jsonl") as f:
                return [json.loads(x) for x in f]
        except OSError:
            return []

    def daemon(self, *svcs):
        self.m.services = lambda: list(svcs)
        for s in svcs:
            s.installed = lambda: True
            s.main_pids = lambda: [1]
            s.processes = lambda st=None: {}
            s.restart = lambda s=s: (self.ran.append(["restart", s.name]), (True, ""))[1]
        self.m.snapshot = lambda *a: "snapshot"
        return self.m.Caretaker()

    def go(self, c, seconds):
        end = self.clock.t + seconds
        while self.clock.t < end:
            c.tick()
            self.clock.t += 5
        self.flush(c)

    def count(self, *cmd):
        return sum(1 for x in self.ran if x[:len(cmd)] == list(cmd))


class RepairTest(Base):
    def service(self, name="player", **kw):
        s = self.m.Service(name, probe=lambda: self.why, **kw)
        self.why = None
        return s

    def test_healthy_is_left_alone(self):
        c = self.daemon(self.service())
        self.go(c, 3 * 3600)
        self.assertEqual(self.count("restart"), 0)
        self.assertEqual([e["kind"] for e in self.events()], ["boot"])

    def test_two_bad_checks_are_forgiven(self):
        c = self.daemon(self.service())
        for _ in range(20):
            self.why = "slow"
            self.go(c, 55)
            self.why = None
            self.go(c, 60)
        self.assertEqual(self.count("restart"), 0)

    def test_restarted_after_three_checks_and_works_again(self):
        c = self.daemon(self.service())
        self.go(c, 60)
        self.why = "doesn't answer"
        t = self.clock.t
        while not self.count("restart"):
            self.go(c, 5)
        self.assertLess(self.clock.t - t, 110)
        self.why = None
        self.go(c, 60)
        self.assertEqual([e["kind"] for e in self.events()], ["boot", "restart", "works again"])

    def test_reboot_when_three_restarts_did_not_help(self):
        c = self.daemon(self.service())
        self.why = "broken"
        self.go(c, 900)
        self.assertEqual(self.count("restart"), 3)
        self.assertGreater(self.count("/sbin/reboot"), 0)
        self.assertEqual(json.load(open(self.root + "/data/rauc/pending")),
                         {"slot": "A", "service": "player"})
        st = json.load(open(self.root + "/data/log/caretaker/state.json"))
        self.assertEqual(st["end"], "caretaker")

    def test_no_reboot_while_something_plays(self):
        self.put("run/audiohub.json", '{"current": "airplay"}')
        c = self.daemon(self.service())
        self.why = "broken"
        self.go(c, 7200)
        self.assertEqual(self.count("/sbin/reboot"), 0)
        self.assertEqual(c.attention(), ["player: broken"])
        self.assertLessEqual(self.count("restart"), 5)      # then once an hour

    def test_no_reboot_without_boot_tries(self):
        self.left = "0"
        c = self.daemon(self.service())
        self.why = "broken"
        self.go(c, 7200)
        self.assertEqual(self.count("/sbin/reboot"), 0)
        self.assertEqual(sum(e["kind"] == "stays up" for e in self.events()), 1)

    def test_spotify_is_not_worth_a_reboot(self):
        c = self.daemon(self.service("soloist", reboot=False))
        self.why = "broken"
        self.go(c, 7200)
        self.assertEqual(self.count("/sbin/reboot"), 0)

    def test_a_cut_off_selftest_does_not_block_reboots_for_good(self):
        c = self.daemon(self.service())
        self.put("run/caretaker.req/fast", "")
        f = self.root + "/run/caretaker.req/fast"
        os.utime(f, (self.clock.time(),) * 2)
        self.why = "broken"
        self.go(c, 1500)
        self.assertEqual(self.count("/sbin/reboot"), 0)
        self.go(c, 1500)
        self.assertGreater(self.count("/sbin/reboot"), 0)

    def test_hold(self):
        c = self.daemon(self.service())
        self.put("run/caretaker.req/hold", "30")
        self.why = "being worked on"
        self.go(c, 1700)
        self.assertEqual(self.count("restart"), 0)
        self.go(c, 300)
        self.assertGreater(self.count("restart"), 0)

    def test_pending_goes_once_it_works(self):
        self.put("data/rauc/pending", '{"slot": "A", "service": "player"}')
        self.put("run/audioone-mark-good", "bad: still failing after a reboot: player")
        c = self.daemon(self.service())
        self.go(c, 120)
        self.assertFalse(os.path.exists(self.root + "/data/rauc/pending"))
        self.assertEqual(self.count("/etc/init.d/audioone-mark-good", "start"), 1)
        self.assertEqual(self.events()[-1]["kind"], "reboot helped")

    def test_a_reboot_that_did_not_help_is_not_praised(self):
        self.put("data/rauc/pending", '{"slot": "A", "service": "player"}')
        c = self.daemon(self.service())
        self.why = "still broken"
        self.go(c, 200)
        self.why = None                 # somebody repaired it
        self.go(c, 200)
        kinds = [e["kind"] for e in self.events()]
        self.assertIn("repaired", kinds)
        self.assertNotIn("reboot helped", kinds)
        self.assertFalse(os.path.exists(self.root + "/data/rauc/pending"))

    def test_a_real_frozen_process_and_its_child_are_replaced(self):
        """Not simulated: a program stopped dead, whose init script can't
        end it, and the child it leaves behind."""
        os.environ.pop("CARETAKER_ROOT")
        self.m = common.load("caretaker")
        os.environ["CARETAKER_ROOT"] = self.root
        self.m.time = time
        pf = self.root + "/run/x.pid"
        p = subprocess.Popen(["sh", "-c", "sleep 300 & echo $! > %s.child; wait" % pf])
        self.put("run/x.pid", str(p.pid))
        time.sleep(0.5)
        child = int(open(pf + ".child").read())
        s = self.m.Service("x")
        s.main_pids = lambda: [p.pid] if self.m.alive(p.pid) else []
        s.kin = s.processes()
        self.assertEqual(set(s.kin), {p.pid, child})
        self.m.run = lambda cmd, t: (True, "")
        os.kill(p.pid, signal.SIGSTOP)
        self.m.Service.restart(s)
        self.assertFalse(self.m.alive(child))
        self.assertEqual(p.wait(5), -signal.SIGKILL)


class LogbookTest(Base):
    def test_boot_causes(self):
        f, soft, dog, por = self.m.boot_cause, 1 << 19, 1 << 16, 1 << 22
        self.assertIn("first", f(None, por, False))
        self.assertIn("crash", f({"end": None}, por | soft, True))
        self.assertIn("power cut", f({"end": None, "reset": por | soft}, por, False))
        self.assertIn("watchdog", f({"end": None, "reset": por}, por | dog, False))
        self.assertIn("unexpected", f({"end": None, "reset": por | soft}, por | soft, False))
        self.assertIn("normally", f({"end": "shutdown"}, por | soft, False))
        self.assertIn("caretaker", f({"end": "caretaker"}, por | soft, False))

    def test_unexpected_restart_is_dated_and_keeps_the_last_words(self):
        os.makedirs(self.root + "/data/log/caretaker")
        self.put("data/log/caretaker/state.json",
                 '{"boot": "boot0", "end": null, "alive": 1799990000, "reset": 4194304}')
        self.put("data/log/caretaker/events.jsonl",
                 '{"t": 1799995000, "kind": "restart", "text": "x"}\n'
                 '{"t": null, "kind": "kernel error", "text": "clock not set"}\n'
                 '{"t": 1800000700, "kind": "kernel error", "text": "of this boot"}\n')
        self.put("sys/fs/pstore/dmesg-ramoops-0", "Kernel panic - not syncing: hung_task")
        c = self.daemon()
        self.go(c, 10)
        e = self.events()[-1]
        self.assertIn("kernel crash", e["text"])
        self.assertEqual(e["last_sign_of_life"], 1799995000)    # the event, not the note
        d = self.root + "/data/log/caretaker/incidents/"
        self.assertIn("hung_task", gzip.open(d + os.listdir(d)[0], "rt").read())
        self.assertEqual(os.listdir(self.root + "/sys/fs/pstore"), [])

    def test_log_lines(self):
        c = self.daemon()
        pre = "Dec 23 15:00:00 AudioOne "
        self.put("var/log/messages", "\n".join(pre + x for x in (
            "user.info spdifmon: bit-perfect: A Song (12 samples)",
            "user.warn spdifmon: NOT bit-perfect: Bad Song",
            "user.info audiolib: play Someone - A Song (44100 Hz)",
            "user.warn audiolib: slow start: 4.2 s to sound",
            "kern.err kernel: xlnx_snd_card x: 96000 Hz: the other direction holds the 4 Hz clock",
            "kern.err kernel:  xilinx: ASoC: error at snd_soc_link_hw_params on x: -16",
            "kern.err kernel: mmc0: error 1 in 77",
            "kern.err kernel: I/O error, dev sr0, sector 8 op 0x0:(READ) flags 0x0 phys_seg 1 prio class 0",
            "kern.err kernel: Buffer I/O error on dev sr0, logical block 2, async page read",
            "kern.err kernel: sr 0:0:0:0: [sr0] tag#0 Sense Key : 0x5 [current] ",
            "kern.err kernel: mmc0: error 2 in 78")) + "\n")
        c.watch.starting = None         # not at the start
        self.go(c, 10)
        n = c.book.totals["count"]
        self.assertEqual((n["tracks verified"], n["not bit-perfect"], n["tracks chosen"],
                          n["slow start"], n["output busy, retried"], n["kernel error"],
                          n["kernel error lines"]), (1, 1, 1, 1, 1, 1, 2))
        text = open(self.root + "/data/log/caretaker/events.jsonl").read()
        self.assertIn("Bad Song", text)
        self.assertNotIn("A Song", text)

    def test_errors_of_every_start_are_no_news(self):
        line = "Dec 23 15:00:00 AudioOne kern.err kernel: %s\n"
        kinds = lambda: [e["kind"] for e in self.events()]
        self.put("var/log/messages", line % "lm75 0-0049: probe failed with error -110")
        self.go(self.daemon(), 200)
        self.assertEqual(kinds(), ["boot", "start errors"])
        self.put("proc/sys/kernel/random/boot_id", "boot2")
        self.put("var/log/messages", line % "lm75 0-0048: probe failed with error -110"
                 + line % "mmc0: something new")
        c = self.daemon()
        self.go(c, 200)
        self.assertEqual(kinds()[2:], ["boot", "kernel error"])
        with open(self.root + "/var/log/messages", "a") as f:
            f.write(line % "lm75 0-0049: probe failed with error -110")
        self.go(c, 10)                  # hours later it is news
        self.assertEqual(kinds()[4:], ["kernel error"])

    def test_rotation_loses_no_line(self):
        f = self.m.LogFollower()
        p = self.root + "/var/log/messages"
        self.put("var/log/messages", "one\ntw")
        self.assertEqual(f.lines(), ["one"])
        with open(p, "a") as h:
            h.write("o\nthree\n")
        os.rename(p, p + ".0")
        self.put("var/log/messages", "four\n")
        self.assertEqual(f.lines(), ["two", "three", "four"])

    def test_no_names_or_tokens(self):
        r = self.m.redact
        for x in ('x soloist: 2026: playing spotify:track:3q "Secret" by "Nobody" [3:46 / 4:37]',
                  "x audiolib: play Nobody - Secret (Live) (44100 Hz)",
                  "x spdifmon: track: Secret (hashing)",
                  "x spdifmon: bit-perfect: Secret (12 samples)",
                  "x spdifmon: source Secret: {'format': 'flac'}",
                  "x nowplaying: AirPlay acre: Secret"):
            self.assertNotIn("Secret", r(x), x)
            self.assertNotIn("Nobody", r(x), x)
        self.assertIsNone(r("x sshd[1]: Accepted publickey for Secret"))
        self.assertIn("NOT bit-perfect: Bad", r("x spdifmon: NOT bit-perfect: Bad"))

    def test_incidents_are_limited(self):
        b = self.m.Book()
        for i in range(self.m.MAX_INCIDENTS + 15):
            b.put(b._incident, "%03d" % i, "x" * 100)
        self.assertTrue(b.put(lambda: None, wait=20))
        got = os.listdir(self.root + "/data/log/caretaker/incidents")
        self.assertEqual(len(got), self.m.MAX_INCIDENTS)

    def test_a_stuck_card_does_not_stop_the_checks(self):
        c = self.daemon()
        ev = __import__("threading").Event()
        c.book.put(ev.wait)
        t = time.monotonic()
        for i in range(700):
            c.book.event("x", str(i))
        self.assertLess(time.monotonic() - t, 5)
        ev.set()

    def test_stuck_task_is_saved_once(self):
        c = self.daemon()
        self.put("proc/77/task/77/stat", "77 (mmc) D 1 " + "0 " * 40)
        self.put("proc/77/task/77/status", "voluntary_ctxt_switches:\t5\n")
        self.put("proc/77/task/77/comm", "mmc")
        self.go(c, 15)
        self.assertNotIn("stuck in the kernel", [e["kind"] for e in self.events()])
        self.go(c, 40)
        self.assertEqual([e["kind"] for e in self.events()].count("stuck in the kernel"), 1)

    def test_a_busy_card_is_not_stuck(self):
        c = self.daemon()
        for i in range(20):
            self.put("proc/77/task/77/stat", "77 (mmc) D 1 " + "0 " * 40)
            self.put("proc/77/task/77/status", "voluntary_ctxt_switches:\t%d\n" % i)
            self.go(c, 10)
        self.assertNotIn("stuck in the kernel", [e["kind"] for e in self.events()])

    def test_report_and_new_totals(self):
        c = self.daemon()
        c.book.event("restart", "player: gone")
        self.go(c, 10)
        with open(self.root + "/data/log/caretaker/events.jsonl", "a") as f:
            f.write('{"t": 18000')       # a power cut while writing
        self.assertIn("! ", self.m.report())
        self.assertIn("player: gone", self.m.report())
        self.clock.t += 10
        self.put("run/caretaker.req/checked", "")
        self.go(c, 10)
        self.assertEqual(c.book.totals["count"], {})
        self.assertNotIn("player: gone", self.m.report())

    def test_port_that_leaves_callers_waiting(self):
        row = "  0: 00000000:1388 00000000:0000 %s 00000000:%08X 00:0 0 0 0 77\n"
        p = self.m.PortProbe(5000)
        self.assertEqual(p(), "doesn't listen")
        for queue, want in ((0, None), (1, None), (0, None), (1, None),
                            (2, "leaves its callers waiting")):
            self.put("proc/net/tcp", "head\n" + row % ("0A", queue))
            self.assertEqual(p(), want)
        self.put("proc/net/tcp", "head\n" + row % ("01", 0))
        self.assertEqual(p(), "doesn't listen")

    def test_any_port_of_the_service_that_leaves_callers_waiting(self):
        """Soloist frozen on 2026-12-24: its control port was fine, the
        discovery port (another number each time) took no callers."""
        stat = "%d (x) S %d" + " 0" * 17 + " 5"
        for pid, parent, inode in ((10, 1, None), (11, 10, 501), (12, 1, 502)):
            self.put(f"proc/{pid}/stat", stat % (pid, parent))
            os.makedirs(f"{self.root}/proc/{pid}/fd")
            if inode:
                os.symlink(f"socket:[{inode}]", f"{self.root}/proc/{pid}/fd/9")
        self.put("run/soloist.pid", "10\n")
        self.put("run/soloist/state", "running\n")
        row = "  0: 00000000:%04X 00000000:0000 0A 0:%08X 00:0 0 0 0 %d\n"

        def ports(control, own, other):
            self.put("proc/net/tcp", "head\n" + row % (8765, control, 500)
                     + row % (46759, own, 501) + row % (5000, other, 502))
        p = next(s for s in self.m.services() if s.name == "soloist").probe
        hang = "leaves its callers waiting"
        for q, want in (((0, 0, 3), None), ((0, 0, 3), None),   # another's port
                        ((0, 2, 0), None), ((0, 2, 0), hang), ((0, 0, 0), None),
                        ((0, 1, 0), None), ((1, 0, 0), None),   # not the same one
                        ((1, 0, 0), hang)):
            ports(*q)
            self.assertEqual(p(), want, q)
        self.put("run/soloist/state", "expired\n")
        self.assertIsNone(p())

    def test_output_standing_still(self):
        """Its status has the time of day: only the frames count."""
        p = "proc/asound/xlnxspdifsndcar/pcm0p/sub0/status"
        self.put(p, "state: RUNNING\ntrigger_time: 5.1\ntstamp : 7\nhw_ptr : 100\n")
        a = self.m.output_position()
        self.put(p, "state: RUNNING\ntrigger_time: 5.1\ntstamp : 8\nhw_ptr : 100\n")
        self.assertEqual(a, self.m.output_position())


if __name__ == "__main__":
    unittest.main()
