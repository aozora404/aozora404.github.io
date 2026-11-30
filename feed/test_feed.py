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
        c = self.site / "content"
        write(c / "pages/index.en.md", md("Home", nav="1", kana="ホーム"))
        write(c / "pages/index.ja.md", md("ホーム", nav="1"))
        write(c / "pages/about.en.md", md("About"))          # no ja: left out
        # the projects: a section like any other, shown as cards
        write(c / "projects/index.en.md", md("Projects", "Things I've built.", nav="2", layout="cards"))
        write(c / "projects/index.ja.md", md("プロジェクト", nav="2"))
        write(c / "projects/good.en.md", md("Good", "![s](shot.png)", summary="S", order="5",
                                            tags="Python, games", image="shot.png"))
        write(c / "projects/good.ja.md", md("良い", summary="要約"))
        write(c / "projects/later.en.md", md("Later", order="20", image="missing.png"))
        write(c / "projects/later.ja.md", md("後"))
        write(c / "projects/dated.en.md", md("Dated", date="2026-01-01", order="soon"))
        write(c / "projects/dated.ja.md", md("日付"))
        write(c / "projects/shot.png", PNG)
        write(c / "projects/half.en.md", md("Half"))                      # no ja: left out
        write(c / "projects/Bad_Name.en.md", md("Bad"))
        write(c / "projects/secret.txt", "not public")
        self.collector = Collector(self.site, ["en", "ja"], "test")


class ContentTest(Fixture):
    def test_rules(self):
        feed = self.collector.feed()
        self.assertEqual(list(feed.data["pages"]), ["index"])
        self.assertEqual(feed.data["pages"]["index"]["en"]["meta"], {"kana": "ホーム"})
        self.assertNotIn("projects", feed.data)                       # no separate project list any more
        projects = feed.data["sections"]["projects"]
        self.assertEqual(projects["layout"], "cards")
        self.assertEqual(projects["nav"], 2)
        # fixed positions first, then dated; a bad order is ignored
        self.assertEqual([e["id"] for e in projects["entries"]], ["good", "later", "dated"])
        good = projects["entries"][0]
        self.assertEqual(good["image"], "/media/_site-projects/shot.png")
        self.assertEqual(good["tags"], ["Python", "games"])
        self.assertEqual(good["order"], 5)
        self.assertIn('src="/media/_site-projects/shot.png"', good["en"]["html"])
        self.assertIsNone(projects["entries"][1]["image"])
        w = "\n".join(feed.warnings)
        for needle in ("page about: missing about.ja.md", "projects/half: missing half.ja.md",
                       "projects/Bad_Name: name must be", "image 'missing.png' not found",
                       "order 'soon' isn't a whole number"):
            self.assertIn(needle, w)

    def test_layout_defaults_and_checks(self):
        write(self.site / "content/ideas/index.en.md", md("Ideas", layout="grid"))
        write(self.site / "content/ideas/index.ja.md", md("アイデア"))
        feed = self.collector.feed()
        self.assertEqual(feed.data["sections"]["ideas"]["layout"], "list")
        self.assertIn("layout 'grid' isn't list or cards", "\n".join(feed.warnings))

    def test_rebuilds_on_change(self):
        first = self.collector.feed()
        self.assertIs(first, self.collector.feed())
        write(self.site / "content/projects/half.ja.md", md("半分"))
        self.assertEqual(len(self.collector.feed().data["sections"]["projects"]["entries"]), 4)


class SectionsTest(Fixture):
    def setUp(self):
        super().setUp()
        c = self.site / "content"
        write(c / "ideas/index.en.md", md("Ideas", "Half-formed things.", nav="4", description="Notes"))
        write(c / "ideas/index.ja.md", md("アイデア", "生煮え。", nav="4"))
        write(c / "ideas/tea.en.md", md("Tea", "![c](cup.png)", date="2026-11-30", summary="On tea"))
        write(c / "ideas/tea.ja.md", md("茶", date="2026-11-30"))
        write(c / "ideas/old.en.md", md("Old", date="2025-01-02"))
        write(c / "ideas/old.ja.md", md("古い"))
        write(c / "ideas/undated.en.md", md("Undated"))
        write(c / "ideas/undated.ja.md", md("日付なし"))
        write(c / "ideas/wip.en.md", md("WIP", draft="yes"))
        write(c / "ideas/wip.ja.md", md("作業中"))
        write(c / "ideas/half.en.md", md("Half"))                                  # no ja: left out
        write(c / "ideas/bad-date.en.md", md("Bad date", date="30/11/2026"))
        write(c / "ideas/bad-date.ja.md", md("日付不正"))
        write(c / "ideas/cup.png", PNG)
        write(c / "notitle/index.en.md", "no front matter")                       # no title: left out
        write(c / "api/index.en.md", md("Clash"))                                 # reserved name
        write(c / "site.en.md", "---\nname: Amemiya Works\nsee_projects: Look around\n---\nMade with **care**.\n")
        write(c / "site.ja.md", "---\nname: 雨宮製作所\n---\n")
        write(c / "pages/hidden.en.md", md("Hidden", nav="no"))
        write(c / "pages/hidden.ja.md", md("隠し"))

    def test_sections(self):
        feed = self.collector.feed()
        sec = feed.data["sections"]
        self.assertEqual(list(sec), ["ideas", "projects"])
        ideas = sec["ideas"]
        self.assertEqual(ideas["nav"], 4)
        self.assertIn("Half-formed", ideas["en"]["html"])
        self.assertEqual([e["id"] for e in ideas["entries"]], ["tea", "old", "bad-date", "undated"])  # newest first, then undated
        self.assertEqual(ideas["entries"][0]["en"]["summary"], "On tea")
        self.assertIn('src="/media/_site-ideas/cup.png"', ideas["entries"][0]["en"]["html"])
        self.assertIn("cup.png", feed.media["_site-ideas"])
        w = "\n".join(feed.warnings)
        for needle in ("ideas/half: missing half.ja.md", "date '30/11/2026'", "section notitle: index.en.md has no title",
                       "section 'api': needs another name"):
            self.assertIn(needle, w)

    def test_site_file_and_nav(self):
        d = self.collector.feed().data
        self.assertEqual(d["site"]["name"], {"en": "Amemiya Works", "ja": "雨宮製作所"})
        self.assertEqual(d["strings"]["en"], {"seeProjects": "Look around"})
        self.assertIn("<strong>care</strong>", d["footer"]["en"])
        self.assertNotIn("ja", d["footer"])
        self.assertIs(d["pages"]["hidden"]["nav"], False)
        self.assertEqual(d["pages"]["index"]["nav"], 1)

    def test_section_images_served_nothing_else(self):
        httpd = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(self.collector, None))
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        write(self.site / "content/ideas/notes.txt", "private")
        try:
            def status(path):
                try:
                    return urllib.request.urlopen(f"http://127.0.0.1:{httpd.server_port}{path}").status
                except urllib.error.HTTPError as e:
                    return e.code
            self.assertEqual(status("/v1/media/_site-ideas/cup.png"), 200)
            for path in ("/v1/media/_site-ideas/notes.txt", "/v1/media/_site-ideas/tea.en.md",
                         "/v1/media/_site-nope/cup.png", "/v1/media/_site-ideas/..%2Ftea.en.md"):
                self.assertEqual(status(path), 404, path)
        finally:
            httpd.shutdown()
            httpd.server_close()

    def test_page_and_section_name_clash(self):
        write(self.site / "content/pages/ideas.en.md", md("Ideas page"))
        write(self.site / "content/pages/ideas.ja.md", md("ページ"))
        feed = self.collector.feed()
        self.assertNotIn("ideas", feed.data["sections"])
        self.assertIn("section ideas: a page has the same name", "\n".join(feed.warnings))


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
        self.assertEqual(json.loads(body)["sections"]["projects"]["entries"][0]["id"], "good")

    def test_etag(self):
        _, headers, _ = self.get("/v1/site.json")
        self.assertEqual(self.get("/v1/site.json", headers={"If-None-Match": headers["ETag"]})[0], 304)

    def test_media_only_from_content_folders(self):
        status, headers, body = self.get("/v1/media/_site-projects/shot.png")
        self.assertEqual((status, body), (200, PNG))
        self.assertIn("sandbox", headers["Content-Security-Policy"])
        for path in ("/v1/media/_site-projects/secret.txt", "/v1/media/_site-projects/..%2Fpages%2Findex.en.md",
                     "/v1/media/../site/content/projects/shot.png", "/v1/media/_site-projects/good.en.md",
                     "/v1/media/good/shot.png", "/v1/media/nope/shot.png"):
            self.assertEqual(self.get(path)[0], 404, path)


if __name__ == "__main__":
    unittest.main()
