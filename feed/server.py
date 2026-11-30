"""site-feed: serves what home publishes to the website (stdlib only).

  GET /healthz                    {"ok": true}                     (no key)
  GET /v1/site.json               the whole feed (pages, sections, site text)
  GET /v1/media/<id>/<file>       an image from content/media or a section's folder

Only the Cloudflare Worker calls /v1/: it sends the shared key in X-Site-Key, read here
from --key-file. Without a key file the check is off (local testing only; logged).
Listens on 127.0.0.1; Tailscale Funnel (port 10000) is the only way in from outside.

  python3 feed/server.py [--port 8794] [--site <this project>]
  python3 feed/server.py --check        print the feed's warnings and exit (1 if any)
"""
from __future__ import annotations

import argparse
import hashlib
import hmac
import json
import sys
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parent))
from content import ID, MEDIA_TYPES, SITE_MEDIA_ID, Collector  # noqa: E402

SITE_DIR = Path(__file__).resolve().parent.parent
LANGUAGES = ["en", "ja"]
NAME = {"en": "Amemiya Works", "ja": "雨宮製作所"}   # the site's name in each language


def make_handler(collector: Collector, key: bytes | None):
    class Handler(BaseHTTPRequestHandler):
        server_version = "site-feed"
        sys_version = ""

        def log_message(self, fmt, *args):  # one short line per request
            sys.stderr.write(f"{self.command} {self.path} -> {args[1] if len(args) > 1 else ''}\n")

        def send(self, status: int, body: bytes, ctype: str, extra: dict[str, str] | None = None):
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("X-Content-Type-Options", "nosniff")
            for k, v in (extra or {}).items():
                self.send_header(k, v)
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(body)

        def fail(self, status: HTTPStatus):
            self.send(status, json.dumps({"error": status.phrase}).encode(), "application/json")

        def cached(self, body: bytes, ctype: str, max_age: int, extra: dict[str, str] | None = None):
            etag = '"' + hashlib.sha256(body).hexdigest()[:32] + '"'
            headers = {"ETag": etag, "Cache-Control": f"public, max-age={max_age}", **(extra or {})}
            if self.headers.get("If-None-Match") == etag:
                self.send_response(304)
                for k, v in headers.items():
                    self.send_header(k, v)
                self.end_headers()
                return
            self.send(200, body, ctype, headers)

        def do_HEAD(self):
            self.do_GET()

        def do_GET(self):
            path = urlsplit(self.path).path
            if path == "/healthz":
                return self.send(200, b'{"ok": true}', "application/json", {"Cache-Control": "no-store"})
            if not path.startswith("/v1/"):
                return self.fail(HTTPStatus.NOT_FOUND)
            if key is not None and not hmac.compare_digest(self.headers.get("X-Site-Key", "").encode(), key):
                return self.fail(HTTPStatus.FORBIDDEN)
            feed = collector.feed()
            if path == "/v1/site.json":
                body = json.dumps(feed.data, ensure_ascii=False, separators=(",", ":")).encode()
                return self.cached(body, "application/json; charset=utf-8", 30)
            parts = path.split("/")          # ['', 'v1', 'media', id, file]
            if len(parts) == 5 and parts[2] == "media":
                mid, name = unquote(parts[3]), unquote(parts[4])
                # only folders the feed published, and only their own image files
                if "/" not in name and name in feed.media.get(mid, {}):
                    f = feed.media[mid][name]
                    ctype = MEDIA_TYPES[f.suffix.lower()]
                    # an SVG opened directly must not run scripts on the site's origin
                    csp = {"Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; sandbox"}
                    return self.cached(f.read_bytes(), ctype, 3600, csp)
            return self.fail(HTTPStatus.NOT_FOUND)

    return Handler


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port", type=int, default=8794)
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--projects", type=Path, help=argparse.SUPPRESS)   # old units pass it; unused
    ap.add_argument("--site", type=Path, default=SITE_DIR)
    ap.add_argument("--key-file", type=Path, default=Path.home() / ".config/site-feed/key")
    ap.add_argument("--check", action="store_true", help="print warnings and exit")
    args = ap.parse_args()

    collector = Collector(args.site, LANGUAGES, NAME)
    feed = collector.feed()
    for w in feed.warnings:
        print(f"warning: {w}", file=sys.stderr)
    if args.check:
        d = feed.data
        print(f"{len(d['pages'])} pages: " + ", ".join(d["pages"]))
        for sec, v in d["sections"].items():
            print(f"section {sec}: {len(v['entries'])} entries: " + ", ".join(e["id"] for e in v["entries"]))
        return 1 if feed.warnings else 0

    key = args.key_file.read_bytes().strip() if args.key_file.is_file() else None
    if key is None:
        print(f"warning: no key file at {args.key_file}: /v1/ is open to anyone who can reach this port", file=sys.stderr)
    server = ThreadingHTTPServer((args.host, args.port), make_handler(collector, key))
    print(f"site-feed on http://{args.host}:{args.port} ({len(feed.data['sections'])} sections)", file=sys.stderr)
    server.serve_forever()
    return 0


if __name__ == "__main__":
    sys.exit(main())
