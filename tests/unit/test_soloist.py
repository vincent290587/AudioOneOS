"""soloist-run: nothing that happens to its logger may freeze the player."""
import os
import signal
import subprocess
import tempfile
import time
import unittest

import common

PLAYER = """#!/bin/sh
trap '' TERM
i=0
while :; do
	i=$((i + 1))
	echo "line $i %s"
	echo $i > "$COUNT"
	sleep 0.01
done
""" % ("x" * 1000)
LOGGER = """#!/bin/sh
[ $# -gt 2 ] && exit 0
echo $$ >> "$PIDS"
exec cat > /dev/null
"""


class SoloistRunTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        t = self.t = self.tmp.name
        os.makedirs(t + "/bin")
        os.makedirs(t + "/run")
        with open(os.environ.get("SOLOIST_RUN") or common.path("soloist", "soloist-run")) as f:
            s = f.read()
        for a, b in (("/run/soloist", t + "/run"), ("/etc/soloist.conf", t + "/conf"),
                     ("/data/etc/soloist", t + "/none")):
            self.assertIn(a, s)
            s = s.replace(a, b)
        self.write("soloist-run", s)
        self.write("conf", f"DIR={t}\nNAME=x\nWS=x\nHOLD=1\nLEADIN=1\nCACHE_MB=1\nOPTS=\n")
        self.write("soloist", PLAYER)
        self.write("bin/logger", LOGGER)
        env = dict(os.environ, PATH=t + "/bin:" + os.environ["PATH"],
                   COUNT=t + "/count", PIDS=t + "/pids")
        self.p = subprocess.Popen(["sh", t + "/soloist-run"], env=env,
                                  start_new_session=True)

    def tearDown(self):
        try:
            os.killpg(self.p.pid, signal.SIGKILL)   # only what this test started
        except ProcessLookupError:
            pass
        self.p.wait()
        self.tmp.cleanup()

    def write(self, name, text):
        with open(f"{self.t}/{name}", "w") as f:
            f.write(text)
        os.chmod(f"{self.t}/{name}", 0o755)

    def numbers(self, name):
        try:
            with open(f"{self.t}/{name}") as f:
                return [int(x) for x in f.read().split()]
        except OSError:
            return []

    def until(self, what, seconds=15):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            if what():
                return True
            time.sleep(0.05)
        return False

    def members(self):
        r = subprocess.run(["ps", "-o", "stat=,args=", "-g", str(self.p.pid)],
                           capture_output=True, text=True)
        return [x for x in r.stdout.splitlines() if x[0] != "Z" and "sleep" not in x]

    def test_player_outlives_its_logger(self):
        self.assertTrue(self.until(lambda: self.numbers("count") and self.numbers("pids")))
        os.kill(self.numbers("pids")[0], signal.SIGKILL)
        n = (self.numbers("count") or [0])[0]
        # 300 KB more than the FIFO (64 KB) could hold
        self.assertTrue(self.until(lambda: (self.numbers("count") or [0])[0] > n + 360),
                        "the player froze")
        self.assertEqual(len(self.numbers("pids")), 2)

    def test_stop_ends_a_player_that_ignores_term(self):
        self.assertTrue(self.until(lambda: self.numbers("count") and self.numbers("pids")))
        t = time.monotonic()
        self.p.terminate()
        self.p.wait(10)
        self.assertLess(time.monotonic() - t, 4.5)      # the init script waits 5 s
        self.assertTrue(self.until(lambda: not self.members(), 3), self.members())


if __name__ == "__main__":
    unittest.main()
