"""Nothing private in git: keys, tokens, or Spotify's binary."""
import re
import subprocess
import unittest

import common

SECRET = re.compile(rb"-----BEGIN [A-Z ]*PRIVATE KEY-----\s*\n[A-Za-z0-9+/=]{20}"
                    rb"|SOLOIST_API_KEY=[\"']?[A-Za-z0-9_-]{12}"
                    rb"|\"refresh_token\":\s*\"[A-Za-z0-9_-]{20}")


class RepoTest(unittest.TestCase):
    def test_no_secrets_or_binaries(self):
        files = subprocess.run(["git", "ls-files", "-z"], cwd=common.TOP, check=True,
                               capture_output=True).stdout.decode().split("\0")
        bad = []
        for f in filter(None, files):
            try:
                with open(common.TOP + "/" + f, "rb") as h:
                    data = h.read()
            except (FileNotFoundError, IsADirectoryError):
                continue
            if SECRET.search(data) or data[:4] == b"\x7fELF" or f.endswith((".raucb", ".key.pem")):
                bad.append(f)
        self.assertEqual(bad, [])


if __name__ == "__main__":
    unittest.main()
