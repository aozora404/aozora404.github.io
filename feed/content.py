"""Collect everything home publishes into one feed (stdlib only).

Two sources, both opt-in by folder:
  <site>/content/pages/<slug>.<lang>.md   site pages (index = home page, about, ...)
  <site>/content/media/<file>             their images: ![x](file.png)
  <projects>/<id>/website/                 a project on the site:
      meta.json   {"order": 10, "tags": [...], "links": [{"label": {"en": .., "ja": ..}, "url": ..}],
                   "image": "cover.png"}            (all optional)
      <lang>.md   one per language, required for every language
      *.png ...   media, referenced by bare file name

A .md file starts with a front-matter block:
  ---
  title: LAN Tabletop
  summary: One line for lists and link previews     (projects)
  description: One line for link previews           (pages)
  nav: 2                                            (pages: position in the menu)
  ---
Other keys are passed to the app as-is in "meta" (pages), e.g. the home page's
`kana` and `affiliation` (lines separated by " | ").
Anything that breaks a rule (missing language, bad id, no title) is left out and
reported in Feed.warnings; it never breaks the rest of the site.
"""
from __future__ import annotations

import json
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
    def __init__(self, site_dir: Path, projects_dir: Path, languages: list[str], name: str | dict[str, str]):
        self.site_dir, self.projects_dir = site_dir, projects_dir
        self.languages, self.name = languages, name
        self._sig: tuple | None = None
        self._feed: Feed | None = None

    # -- change detection: rebuild only when a source file changed
    def _sources(self) -> list[Path]:
        files = list((self.site_dir / "content").rglob("*"))
        for pub in self.projects_dir.glob("*/website"):
            files.extend(pub.iterdir())
        return sorted(f for f in files if f.is_file())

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
                pages[slug] = {"nav": int(nav) if nav and nav.isdigit() else None, **entry}
        if "index" not in pages:
            warnings.append("page index (the home page) is missing")

        # projects
        projects = []
        for pub in sorted(self.projects_dir.glob("*/website")):
            pid = pub.parent.name.lower()
            if not ID.match(pid) or pid == SITE_MEDIA_ID:
                warnings.append(f"project folder {pub.parent.name!r}: name must be lowercase letters, digits and dashes")
                continue
            try:
                meta_json = json.loads((pub / "meta.json").read_text(encoding="utf-8")) if (pub / "meta.json").is_file() else {}
            except json.JSONDecodeError as e:
                warnings.append(f"project {pid}: meta.json: {e}")
                continue
            media[pid] = self._media_of(pub)
            item = {"id": pid, "order": int(meta_json.get("order", 100)),
                    "tags": [str(t) for t in meta_json.get("tags", [])], "links": [], "image": None}
            image = meta_json.get("image")
            if image:
                if image in media[pid]:
                    item["image"] = f"/media/{pid}/{image}"
                else:
                    warnings.append(f"project {pid}: image {image!r} not found in website/")
            for link in meta_json.get("links", []):
                url = str(link.get("url", ""))
                if not re.match(r"^https?://", url):
                    warnings.append(f"project {pid}: link {url!r} skipped (http/https only)")
                    continue
                label = link.get("label", url)
                item["links"].append({"url": url, "label": label if isinstance(label, dict) else {l: str(label) for l in self.languages}})
            updated = 0.0
            for lang in self.languages:
                f = pub / f"{lang}.md"
                if not f.is_file():
                    warnings.append(f"project {pid}: missing website/{lang}.md")
                    del media[pid]          # a project left out serves nothing
                    break
                meta, body = front_matter(f.read_text(encoding="utf-8"))
                if not meta.get("title"):
                    warnings.append(f"project {pid}: website/{lang}.md has no title")
                    del media[pid]
                    break
                updated = max(updated, f.stat().st_mtime)
                item[lang] = {"title": meta["title"], "summary": meta.get("summary", ""),
                              "html": render(body, media_url(pid))}
            else:
                item["updated"] = datetime.fromtimestamp(updated, timezone.utc).date().isoformat()
                newest = max(newest, updated)
                projects.append(item)
        projects.sort(key=lambda p: (p["order"], p["id"]))

        data = {
            "version": 1,
            "site": {"name": self.name, "languages": self.languages},
            "updated": datetime.fromtimestamp(newest or 0, timezone.utc).isoformat(timespec="seconds"),
            "pages": pages,
            "projects": projects,
        }
        return Feed(data, media, warnings)
