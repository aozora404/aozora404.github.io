"""Collect everything home publishes into one feed (stdlib only).

Sources, all under <site>/content/:
  site.<lang>.md           the site itself: name, interface text (front matter),
                           footer (body). Any key left out keeps the built-in text.
  pages/<slug>.<lang>.md   site pages (index = home page, about, ...)
  media/<file>             their images: ![x](file.png)
  <section>/               a section: one menu entry, a page listing its entries
      index.<lang>.md      the section's title, description, nav, layout; body = intro
      <slug>.<lang>.md     an entry at /<section>/<slug>/
      *.png ...            images for the section's entries
  The projects are just a section (content/projects/, layout: cards).

A .md file starts with a front-matter block:
  ---
  title: LAN Tabletop
  description: One line for link previews           (pages, sections)
  summary: One line for lists and link previews     (entries)
  nav: 2                                            (pages, sections: position in the menu;
                                                     "no" keeps it out; unset = after the numbered ones)
  layout: cards                                     (sections: entries as cards with picture
                                                     and tags; default: a plain list)
  date: 2026-11-30   draft: yes                     (entries: shown, sorts newest first / hidden)
  order: 10                                         (entries: fixed position, before dated ones)
  tags: Python, games                               (entries: shown on cards and the entry page)
  image: cover.png                                  (entries: a picture in the section's folder)
  ---
Other keys are passed to the app as-is in "meta" (pages), e.g. the home page's
`kana`, `affiliation` (lines separated by " | ") and `featured` (the section whose
first entries the home page shows; default projects, "no" for none).
Anything that breaks a rule (missing language, bad id, no title) is left out and
reported in Feed.warnings; it never breaks the rest of the site.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from markdown import render

ID = re.compile(r"^[a-z0-9][a-z0-9-]{0,62}$")
SITE_MEDIA_ID = "_site"
MEDIA_TYPES = {
    ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp",
    ".gif": "image/gif", ".avif": "image/avif", ".svg": "image/svg+xml",
}
FRONT = re.compile(r"\A---\n(.*?)\n---\n?", re.S)
DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
NO = {"no", "false", "off", "hide", "hidden", "none"}
# folder names that can't be sections: the fixed parts of the site's addresses and of content/
RESERVED = {"pages", "media", "api", "assets", "index", "v1"}
LAYOUTS = {"list", "cards"}


def nav_of(value: str | None):
    """Menu position from front matter: a number, False (kept out of the menu) or None (automatic)."""
    if value is None or value == "":
        return None
    if value.strip().lower() in NO:
        return False
    return int(value) if value.strip().isdigit() else None


def camel(key: str) -> str:
    """Front-matter keys are snake_case (see_projects); the app's strings are camelCase (seeProjects)."""
    head, *rest = key.split("_")
    return head + "".join(w[:1].upper() + w[1:] for w in rest)


def front_matter(text: str) -> tuple[dict[str, str], str]:
    text = text.replace("\r\n", "\n")
    m = FRONT.match(text)
    if not m:
        return {}, text
    meta = {}
    for line in m.group(1).splitlines():
        if ":" in line:
            k, v = line.split(":", 1)
            meta[k.strip().lower()] = v.strip()
    return meta, text[m.end():]


@dataclass
class Feed:
    data: dict
    media: dict[str, dict[str, Path]]          # media id -> file name -> path
    warnings: list[str] = field(default_factory=list)


class Collector:
    def __init__(self, site_dir: Path, languages: list[str], name: str | dict[str, str]):
        self.site_dir = site_dir
        self.languages, self.name = languages, name
        self._sig: tuple | None = None
        self._feed: Feed | None = None

    # -- change detection: rebuild only when a source file changed
    def _sources(self) -> list[Path]:
        return sorted(f for f in (self.site_dir / "content").rglob("*") if f.is_file())

    def feed(self) -> Feed:
        files = self._sources()
        sig = tuple((str(f), f.stat().st_mtime_ns, f.stat().st_size) for f in files)
        if sig != self._sig or self._feed is None:
            self._feed, self._sig = self._build(), sig
        return self._feed

    # -- building
    def _media_of(self, folder: Path) -> dict[str, Path]:
        if not folder.is_dir():
            return {}
        return {f.name: f for f in folder.iterdir() if f.is_file() and f.suffix.lower() in MEDIA_TYPES}

    def _build(self) -> Feed:
        warnings: list[str] = []
        media: dict[str, dict[str, Path]] = {}
        newest = 0.0

        def media_url(mid: str):
            return lambda name: f"/media/{mid}/{name}" if name in media.get(mid, {}) else None

        # pages
        media[SITE_MEDIA_ID] = self._media_of(self.site_dir / "content" / "media")
        pages: dict[str, dict] = {}
        page_dir = self.site_dir / "content" / "pages"
        slugs = sorted({p.name.split(".")[0] for p in page_dir.glob("*.md")}) if page_dir.is_dir() else []
        for slug in slugs:
            if not ID.match(slug):
                warnings.append(f"page {slug!r}: name must be lowercase letters, digits and dashes")
                continue
            entry, nav = {}, None
            for lang in self.languages:
                f = page_dir / f"{slug}.{lang}.md"
                if not f.is_file():
                    warnings.append(f"page {slug}: missing {f.name}")
                    break
                meta, body = front_matter(f.read_text(encoding="utf-8"))
                if not meta.get("title"):
                    warnings.append(f"page {slug}: {f.name} has no title")
                    break
                newest = max(newest, f.stat().st_mtime)
                nav = meta.get("nav", nav)
                extra = {k: v for k, v in meta.items() if k not in ("title", "description", "nav")}
                entry[lang] = {"title": meta["title"], "description": meta.get("description", ""),
                               "meta": extra, "html": render(body, media_url(SITE_MEDIA_ID))}
            else:
                pages[slug] = {"nav": nav_of(nav), **entry}
        if "index" not in pages:
            warnings.append("page index (the home page) is missing")

        # the site file: name, interface text, footer
        content_dir = self.site_dir / "content"
        name = dict(self.name) if isinstance(self.name, dict) else {l: self.name for l in self.languages}
        strings: dict[str, dict[str, str]] = {}
        footer: dict[str, str] = {}
        for lang in self.languages:
            f = content_dir / f"site.{lang}.md"
            if not f.is_file():
                continue
            meta, body = front_matter(f.read_text(encoding="utf-8"))
            newest = max(newest, f.stat().st_mtime)
            if meta.get("name"):
                name[lang] = meta["name"]
            strings[lang] = {camel(k): v for k, v in meta.items() if k != "name" and v}
            if body.strip():
                footer[lang] = render(body, media_url(SITE_MEDIA_ID))

        # sections: every other folder in content/
        sections: dict[str, dict] = {}
        folders = sorted(d for d in content_dir.iterdir() if d.is_dir()) if content_dir.is_dir() else []
        for d in folders:
            sec = d.name
            if sec in ("pages", "media"):
                continue
            if not ID.match(sec) or sec in RESERVED or sec in self.languages:
                warnings.append(f"section {sec!r}: needs another name (lowercase letters, digits and dashes; "
                                f"not {', '.join(sorted(RESERVED | set(self.languages)))})")
                continue
            if sec in pages:
                warnings.append(f"section {sec}: a page has the same name; the page wins (rename one)")
                continue
            mid = f"{SITE_MEDIA_ID}-{sec}"
            media[mid] = self._media_of(d)
            head, nav, layout = {}, None, None
            for lang in self.languages:
                f = d / f"index.{lang}.md"
                if not f.is_file():
                    warnings.append(f"section {sec}: missing {f.name} (its title)")
                    break
                meta, body = front_matter(f.read_text(encoding="utf-8"))
                if not meta.get("title"):
                    warnings.append(f"section {sec}: {f.name} has no title")
                    break
                nav = meta.get("nav", nav)
                if meta.get("layout"):
                    if meta["layout"].lower() in LAYOUTS:
                        layout = layout or meta["layout"].lower()
                    else:
                        warnings.append(f"section {sec}: layout {meta['layout']!r} isn't list or cards; ignored")
                head[lang] = {"title": meta["title"], "description": meta.get("description", ""),
                              "html": render(body, media_url(mid))}
            else:
                entries = []
                for slug in sorted({f.name.split(".")[0] for f in d.glob("*.md")} - {"index"}):
                    if not ID.match(slug):
                        warnings.append(f"{sec}/{slug}: name must be lowercase letters, digits and dashes")
                        continue
                    item, date, draft = {"id": slug}, "", False
                    order, tags, image = None, None, None
                    for lang in self.languages:
                        f = d / f"{slug}.{lang}.md"
                        if not f.is_file():
                            warnings.append(f"{sec}/{slug}: missing {f.name}")
                            break
                        meta, body = front_matter(f.read_text(encoding="utf-8"))
                        if not meta.get("title"):
                            warnings.append(f"{sec}/{slug}: {f.name} has no title")
                            break
                        draft = draft or meta.get("draft", "").lower() in ("yes", "true", "on")
                        if meta.get("date"):
                            if DATE.match(meta["date"]):
                                date = date or meta["date"]
                            else:
                                warnings.append(f"{sec}/{slug}: date {meta['date']!r} isn't YYYY-MM-DD; ignored")
                        if meta.get("order"):
                            if re.match(r"^-?\d+$", meta["order"]):
                                order = order if order is not None else int(meta["order"])
                            else:
                                warnings.append(f"{sec}/{slug}: order {meta['order']!r} isn't a whole number; ignored")
                        if meta.get("tags") and tags is None:
                            tags = [t.strip() for t in meta["tags"].split(",") if t.strip()]
                        if meta.get("image") and image is None:
                            if meta["image"] in media[mid]:
                                image = f"/media/{mid}/{meta['image']}"
                            else:
                                warnings.append(f"{sec}/{slug}: image {meta['image']!r} not found in content/{sec}/")
                                image = ""
                        newest = max(newest, f.stat().st_mtime)
                        item[lang] = {"title": meta["title"],
                                      "summary": meta.get("summary") or meta.get("description", ""),
                                      "html": render(body, media_url(mid))}
                    else:
                        if not draft:
                            item.update(date=date or None, order=order, tags=tags or [], image=image or None)
                            entries.append(item)
                # fixed positions first (order), then newest first (date), then A to Z
                ordered = sorted((e for e in entries if e["order"] is not None), key=lambda e: (e["order"], e["id"]))
                rest = [e for e in entries if e["order"] is None]
                dated = sorted((e for e in rest if e["date"]), key=lambda e: (e["date"], e["id"]), reverse=True)
                entries = ordered + dated + [e for e in rest if not e["date"]]
                sections[sec] = {"nav": nav_of(nav), "layout": layout or "list", **head, "entries": entries}
                continue
            del media[mid]          # a section left out serves nothing

        data = {
            "version": 1,
            "site": {"name": name, "languages": self.languages},
            "strings": strings,
            "footer": footer,
            "updated": datetime.fromtimestamp(newest or 0, timezone.utc).isoformat(timespec="seconds"),
            "pages": pages,
            "sections": sections,
        }
        return Feed(data, media, warnings)
