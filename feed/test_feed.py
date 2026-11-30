"""Tests for site-feed: python3 -m unittest discover -s feed"""
from __future__ import annotations

import json
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from content import Collector  # noqa: E402
from markdown import render  # noqa: E402
from server import make_handler  # noqa: E402

PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 16


def write(path: Path, text: str | bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text if isinstance(text, bytes) else text.encode())


def md(title: str, body: str = "Body.", **meta: str) -> str:
    extra = "".join(f"{k}: {v}\n" for k, v in meta.items())
    return f"---\ntitle: {title}\n{extra}---\n{body}\n"


class MarkdownTest(unittest.TestCase):
    def test_blocks(self):
        out = render("# Hi\n\nOne\ntwo\n\n- a\n- b\n\n1. x\n\n> q\n\n```py\n<b>\n```\n\n---")
        self.assertIn("<h1>Hi</h1>", out)
        self.assertIn("<p>One two</p>", out)
        self.assertIn("<ul><li>a</li><li>b</li></ul>", out)
        self.assertIn("<ol><li>x</li></ol>", out)
        self.assertIn("<blockquote><p>q</p></blockquote>", out)
        self.assertIn('<pre><code class="language-py">&lt;b&gt;</code></pre>', out)
        self.assertIn("<hr>", out)

    def test_inline(self):
        out = render("**b** *i* `<x>` [t](https://e.com)")
        self.assertEqual(out, '<p><strong>b</strong> <em>i</em> <code>&lt;x&gt;</code> '
                              '<a href="https://e.com" rel="noopener">t</a></p>')

    def test_raw_html_and_bad_urls_are_neutralised(self):
        out = render('<script>alert(1)</script> [x](javascript:alert(1)) ![y](data:image/png;base64,AA)')
        self.assertNotIn("<script", out)
        self.assertNotIn("javascript:", out.replace("&lt;", ""))
        self.assertIn("&lt;script&gt;", out)
        self.assertNotIn('href="javascript', out)

    def test_media_names_resolve_only_when_known(self):
        media = lambda n: "/media/p/shot.png" if n == "shot.png" else None
        self.assertIn('src="/media/p/shot.png"', render("![s](shot.png)", media))
        self.assertNotIn("<img", render("![s](other.png)", media))


class Fixture(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.site = self.tmp / "site"
        self.projects = self.tmp
        write(self.site / "content/pages/index.en.md", md("Home", nav="1", kana="ホーム"))
        write(self.site / "content/pages/index.ja.md", md("ホーム", nav="1"))
        write(self.site / "content/pages/about.en.md", md("About"))          # no ja: left out
        write(self.tmp / "good/website/en.md", md("Good", "![s](shot.png)", summary="S"))
        write(self.tmp / "good/website/ja.md", md("良い", summary="要約"))
        write(self.tmp / "good/website/shot.png", PNG)
        write(self.tmp / "good/website/meta.json", json.dumps({
            "order": 5, "image": "shot.png", "tags": ["t"],
            "links": [{"label": "Repo", "url": "https://e.com"}, {"url": "javascript:x"}]}))
        write(self.tmp / "good/secret.md", "not public")
        write(self.tmp / "half/website/en.md", md("Half"))                      # no ja: left out
        write(self.tmp / "half/website/pic.png", PNG)
        write(self.tmp / "Bad_Name/website/en.md", md("Bad"))
        self.collector = Collector(self.site, self.projects, ["en", "ja"], "test")


class ContentTest(Fixture):
    def test_rules(self):
        feed = self.collector.feed()
        self.assertEqual(list(feed.data["pages"]), ["index"])
        self.assertEqual(feed.data["pages"]["index"]["en"]["meta"], {"kana": "ホーム"})
        self.assertEqual([p["id"] for p in feed.data["projects"]], ["good"])
        good = feed.data["projects"][0]
        self.assertEqual(good["image"], "/media/good/shot.png")
        self.assertEqual([l["url"] for l in good["links"]], ["https://e.com"])
        self.assertEqual(good["links"][0]["label"], {"en": "Repo", "ja": "Repo"})
        self.assertIn('src="/media/good/shot.png"', good["en"]["html"])
        w = "\n".join(feed.warnings)
        for needle in ("page about: missing about.ja.md", "project half: missing website/ja.md",
                       "'Bad_Name'", "javascript:x"):
            self.assertIn(needle, w)

    def test_rebuilds_on_change(self):
        first = self.collector.feed()
        self.assertIs(first, self.collector.feed())
        write(self.tmp / "half/website/ja.md", md("半分"))
        self.assertEqual(len(self.collector.feed().data["projects"]), 2)


class ServerTest(Fixture):
    def setUp(self):
        super().setUp()
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(self.collector, b"k3y"))
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        self.base = f"http://127.0.0.1:{self.httpd.server_port}"

    def tearDown(self):
        self.httpd.shutdown()
        self.httpd.server_close()

    def get(self, path, key="k3y", headers=None):
        req = urllib.request.Request(self.base + path, headers={**({"X-Site-Key": key} if key else {}), **(headers or {})})
        try:
            with urllib.request.urlopen(req) as r:
                return r.status, dict(r.headers), r.read()
        except urllib.error.HTTPError as e:
            return e.code, dict(e.headers), e.read()

    def test_health_needs_no_key(self):
        self.assertEqual(self.get("/healthz", key=None)[0], 200)

    def test_key_required(self):
        self.assertEqual(self.get("/v1/site.json", key=None)[0], 403)
        self.assertEqual(self.get("/v1/site.json", key="wrong")[0], 403)
        status, headers, body = self.get("/v1/site.json")
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)["projects"][0]["id"], "good")

    def test_etag(self):
        _, headers, _ = self.get("/v1/site.json")
        self.assertEqual(self.get("/v1/site.json", headers={"If-None-Match": headers["ETag"]})[0], 304)

    def test_media_only_from_website_folders(self):
        status, headers, body = self.get("/v1/media/good/shot.png")
        self.assertEqual((status, body), (200, PNG))
        self.assertIn("sandbox", headers["Content-Security-Policy"])
        for path in ("/v1/media/good/secret.md", "/v1/media/good/..%2Fsecret.md", "/v1/media/../good/website/shot.png",
                     "/v1/media/half/en.md", "/v1/media/half/pic.png", "/v1/media/nope/shot.png"):
            self.assertEqual(self.get(path)[0], 404, path)


if __name__ == "__main__":
    unittest.main()
