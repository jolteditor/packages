"""Serves what packages.jolteditor.com and GitHub do in the tests: SITE with its _redirects, and the releases in FOLDER.

    server.py SITE FOLDER
"""

import re
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

site, folder = Path(sys.argv[1]), Path(sys.argv[2])
rules = []
for line in (site / "_redirects").read_text().splitlines():
    source, target, _ = line.split()
    # Cloudflare's: a placeholder is everything up to the next slash.
    rules.append((re.compile(re.sub(r":([a-z]\w*)", r"(?P<\1>[^/]+)", source)), re.sub(r":([a-z]\w*)", r"\\g<\1>", target)))


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        release = re.fullmatch(r"/jolteditor/([^/]+)/releases/download/([^/]+)/([^/]+)", self.path)
        path = folder.joinpath(*release.groups()) if release else site / self.path[1:]
        if path.is_file():
            self.send_response(200)
            self.send_header("Content-Length", str(path.stat().st_size))
            self.end_headers()
            self.wfile.write(path.read_bytes())
            return
        for source, target in rules:
            if match := source.fullmatch(self.path):
                self.send_response(302)
                # The part with the scheme isn't a placeholder.
                self.send_header("Location", match.expand(target))
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
        self.send_error(404)

    do_HEAD = do_GET


ThreadingHTTPServer(("", 80), Handler).serve_forever()
