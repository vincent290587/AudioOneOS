#!/usr/bin/env python3
"""Try the library page from this checkout before it is on the box:
webui.py [HOST] [PORT], then open http://localhost:8090

The page and the radio stations' songs come from here, everything else from
the box: what you click really plays there. Only this PC can open it."""
import importlib.machinery
import importlib.util
import os
import sys
import urllib.error
import urllib.request

sys.dont_write_bytecode = True
FILES = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                     "../project-spec/meta-user/recipes-user/audiolib/files")
BOX = "http://" + (sys.argv[1] if len(sys.argv) > 1 else "audioone.local")
loader = importlib.machinery.SourceFileLoader("audiolib", FILES + "/audiolib")
A = importlib.util.module_from_spec(importlib.util.spec_from_loader("audiolib", loader))
loader.exec_module(A)


class Handler(A.Handler):
    def proxy(self, body=None):
        r = urllib.request.Request(BOX + self.path, body, {"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(r, timeout=30) as a:
                self.send(a.status, a.read(), a.headers["Content-Type"])
        except urllib.error.HTTPError as e:
            self.send(e.code, e.read())
        except OSError as e:
            self.send(502, {"error": str(e)})

    def do_GET(self):
        if self.path.startswith("/api") and self.path != "/api/radios":
            return self.proxy()
        super().do_GET()

    def do_POST(self):
        self.proxy(self.rfile.read(int(self.headers.get("Content-Length") or 0)))


port = int(sys.argv[2]) if len(sys.argv) > 2 else 8090
srv = A.ThreadingHTTPServer(("127.0.0.1", port), Handler)
srv.daemon_threads = True
srv.page, srv.radio, srv.lib, srv.player = FILES + "/index.html", A.Radio(), None, None
print(f"http://localhost:{port}  (plays on {BOX})", flush=True)
try:
    srv.serve_forever()
except KeyboardInterrupt:
    pass
