"""Build the site into _site/ (Python stdlib only).

Sources
  site.json            site settings: url, optional domain, languages (first = default)
  strings.json         per-language UI strings (nav labels, footer, ...)
  layout.html          page template; {{name}} placeholders
  pages/<lang>/*.html  page bodies; first lines may hold <!-- key: value --> metadata
                       (title, description, nav: order number to show in the nav)
  projects.json        project list, rendered wherever a page says {{projects}}
  static/              copied as is

Output
  default language at /, others at /<lang>/; page foo.html -> foo/index.html
  (index.html -> the language root). Also 404.html, sitemap.xml, robots.txt and
  CNAME when site.json sets a domain.

Every page must exist in every language, and every internal link must resolve:
the build fails otherwise.
"""
from __future__ import annotations

import html
import json
import re
import shutil
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "_site"
META = re.compile(r"^\s*<!--\s*([a-z_]+)\s*:\s*(.*?)\s*-->\s*$")
SLOT = re.compile(r"\{\{\s*([a-z_]+)\s*\}\}")


def load(name: str):
    return json.loads((ROOT / name).read_text(encoding="utf-8"))


def fill(template: str, values: dict[str, str]) -> str:
    def sub(m: re.Match) -> str:
        if m.group(1) not in values:
            raise KeyError(f"no value for {{{{{m.group(1)}}}}}")
        return values[m.group(1)]
    return SLOT.sub(sub, template)


class Page:
    def __init__(self, lang: str, path: Path):
        self.lang, self.slug = lang, path.stem
        self.meta: dict[str, str] = {}
        lines = path.read_text(encoding="utf-8").splitlines()
        while lines and (m := META.match(lines[0])):
            self.meta[m.group(1)] = m.group(2)
            lines.pop(0)
        # comments are notes to the author (TODOs); keep them out of the published page
        self.body = re.sub(r"<!--.*?-->[ \t]*\n?", "", "\n".join(lines), flags=re.S).strip() + "\n"
        if "title" not in self.meta:
            raise ValueError(f"{path}: missing <!-- title: ... -->")


class Site:
    def __init__(self):
        self.cfg = load("site.json")
        self.langs: list[str] = self.cfg["languages"]
        self.strings = load("strings.json")
        self.projects = load("projects.json")
        self.layout = (ROOT / "layout.html").read_text(encoding="utf-8")
        self.pages = {lang: {p.stem: Page(lang, p) for p in sorted((ROOT / "pages" / lang).glob("*.html"))}
                      for lang in self.langs}
        slugs = [set(self.pages[lang]) for lang in self.langs]
        if any(s != slugs[0] for s in slugs):
            missing = {lang: sorted(set().union(*slugs) - set(self.pages[lang])) for lang in self.langs}
            raise SystemExit(f"pages missing in some languages: { {k: v for k, v in missing.items() if v} }")

    def href(self, lang: str, slug: str) -> str:
        """Site-relative URL of a page."""
        base = "/" if lang == self.langs[0] else f"/{lang}/"
        return base if slug == "index" else f"{base}{slug}/"

    def out_path(self, lang: str, slug: str) -> Path:
        if slug == "404":
            return OUT / ("404.html" if lang == self.langs[0] else f"{lang}/404.html")
        return OUT / self.href(lang, slug).lstrip("/") / "index.html"

    def nav(self, lang: str, current: str) -> str:
        items = sorted((int(p.meta["nav"]), slug, p) for slug, p in self.pages[lang].items() if "nav" in p.meta)
        links = []
        for _, slug, p in items:
            label = html.escape(p.meta.get("nav_label", p.meta["title"]))
            here = ' aria-current="page"' if slug == current else ""
            links.append(f'<a href="{self.href(lang, slug)}"{here}>{label}</a>')
        return "\n      ".join(links)

    def projects_html(self, lang: str) -> str:
        cards = []
        for p in self.projects:
            name = html.escape(p["name"][lang])
            desc = html.escape(p["description"][lang])
            title = f'<a href="{html.escape(p["url"])}">{name}</a>' if p.get("url") else name
            tags = "".join(f"<li>{html.escape(t)}</li>" for t in p.get("tags", []))
            cards.append(f'<article class="project">\n  <h3>{title}</h3>\n  <p>{desc}</p>\n'
                         f'  <ul class="tags">{tags}</ul>\n</article>')
        return '<div class="projects">\n' + "\n".join(cards) + "\n</div>"

    def render(self, page: Page) -> str:
        lang, slug, s = page.lang, page.slug, self.strings[page.lang]
        url = self.cfg["url"].rstrip("/")
        alternates = [f'<link rel="alternate" hreflang="{l}" href="{url}{self.href(l, slug)}">' for l in self.langs]
        alternates.append(f'<link rel="alternate" hreflang="x-default" href="{url}{self.href(self.langs[0], slug)}">')
        other = [l for l in self.langs if l != lang]
        target = "index" if slug == "404" else slug
        switch = " ".join(f'<a href="{self.href(l, target)}" hreflang="{l}" lang="{l}">{html.escape(self.strings[l]["language_name"])}</a>'
                          for l in other)
        body = fill(page.body, {"projects": self.projects_html(lang)}) if "{{" in page.body else page.body
        site_name = self.cfg["name"]
        title = site_name if slug == "index" else f"{page.meta['title']} — {site_name}"
        return fill(self.layout, {
            "lang": lang,
            "title": html.escape(title),
            "description": html.escape(page.meta.get("description", s["description"])),
            "canonical": "" if slug == "404" else f'<link rel="canonical" href="{url}{self.href(lang, slug)}">',
            "alternates": "\n  ".join(alternates) if slug != "404" else "",
            "home": self.href(lang, "index"),
            "site_name": html.escape(site_name),
            "nav": self.nav(lang, slug),
            "lang_switch": switch,
            "content": body,
            "footer": html.escape(s["footer"]),
            "year": str(date.today().year),
        })

    def build(self) -> None:
        if OUT.exists():
            shutil.rmtree(OUT)
        shutil.copytree(ROOT / "static", OUT)
        for lang in self.langs:
            for page in self.pages[lang].values():
                dest = self.out_path(lang, page.slug)
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_text(self.render(page), encoding="utf-8")
        url = self.cfg["url"].rstrip("/")
        entries = []
        for slug in self.pages[self.langs[0]]:
            if slug == "404":
                continue
            alts = "".join(f'\n    <xhtml:link rel="alternate" hreflang="{l}" href="{url}{self.href(l, slug)}"/>'
                           for l in self.langs)
            for lang in self.langs:
                entries.append(f"  <url>\n    <loc>{url}{self.href(lang, slug)}</loc>{alts}\n  </url>")
        (OUT / "sitemap.xml").write_text(
            '<?xml version="1.0" encoding="UTF-8"?>\n'
            '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" xmlns:xhtml="http://www.w3.org/1999/xhtml">\n'
            + "\n".join(entries) + "\n</urlset>\n", encoding="utf-8")
        (OUT / "robots.txt").write_text(f"User-agent: *\nAllow: /\nSitemap: {url}/sitemap.xml\n", encoding="utf-8")
        (OUT / ".nojekyll").write_text("", encoding="utf-8")
        if self.cfg.get("domain"):
            (OUT / "CNAME").write_text(self.cfg["domain"] + "\n", encoding="utf-8")

    def check_links(self) -> list[str]:
        """Internal href/src targets that don't exist in _site/."""
        bad = []
        for f in OUT.rglob("*.html"):
            for target in re.findall(r'(?:href|src)="(/[^"#?]*)', f.read_text(encoding="utf-8")):
                p = OUT / target.lstrip("/")
                if not (p.is_file() or (p / "index.html").is_file()):
                    bad.append(f"{f.relative_to(OUT)} -> {target}")
        return bad


def main() -> None:
    site = Site()
    site.build()
    bad = site.check_links()
    if bad:
        raise SystemExit("broken internal links:\n  " + "\n  ".join(bad))
    n = sum(len(p) for p in site.pages.values())
    print(f"built {n} pages in {len(site.langs)} languages -> {OUT.relative_to(ROOT)}/")


if __name__ == "__main__":
    sys.exit(main())
