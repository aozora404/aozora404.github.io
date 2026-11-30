"""A small, strict Markdown subset -> HTML (stdlib only).

Supported, and nothing else:
  # .. ###### headings          paragraphs (lines joined)
  - / * bullet lists           1. numbered lists (one level each)
  > quotes                     ``` fenced code (optional language)
  --- horizontal rule          ![alt](src) image on its own line
  inline: `code`, **bold**, *italic*, [text](url)

All text is HTML-escaped; raw HTML is shown as text. Link and image URLs are
limited to http(s), mailto, site-relative paths and same-folder media names;
anything else (javascript:, data:) is dropped. `media` maps a bare file name
to its public URL so authors can write ![shot](screen.png).
"""
from __future__ import annotations

import html
import re
from typing import Callable

_SAFE_URL = re.compile(r"^(https?://|mailto:|/|#)", re.I)
_BARE = re.compile(r"^[A-Za-z0-9._-]+$")


def _url(raw: str, media: Callable[[str], str | None]) -> str | None:
    raw = raw.strip()
    if _BARE.match(raw) and "." in raw:
        return media(raw)
    return raw if _SAFE_URL.match(raw) else None


def _inline(text: str, media: Callable[[str], str | None]) -> str:
    # code spans first, so their contents are not formatted
    parts = re.split(r"(`[^`]+`)", text)
    out = []
    for part in parts:
        if len(part) > 1 and part.startswith("`") and part.endswith("`"):
            out.append(f"<code>{html.escape(part[1:-1])}</code>")
            continue
        s = html.escape(part, quote=False)

        def link(m: re.Match) -> str:
            href = _url(html.unescape(m.group(2)), media)
            if href is None:
                return m.group(1)
            ext = ' rel="noopener"' if href.startswith("http") else ""
            return f'<a href="{html.escape(href)}"{ext}>{m.group(1)}</a>'

        s = re.sub(r"\[([^\]]+)\]\(([^)\s]+)\)", link, s)
        s = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", s)
        s = re.sub(r"(?<![*\w])\*([^*\s][^*]*)\*(?![*\w])", r"<em>\1</em>", s)
        out.append(s)
    return "".join(out)


def render(md: str, media: Callable[[str], str | None] = lambda name: None) -> str:
    lines = md.replace("\r\n", "\n").split("\n")
    out: list[str] = []
    para: list[str] = []
    i = 0

    def flush() -> None:
        if para:
            out.append(f"<p>{_inline(' '.join(para), media)}</p>")
            para.clear()

    while i < len(lines):
        line = lines[i]
        stripped = line.strip()
        if not stripped:
            flush()
            i += 1
            continue
        if stripped.startswith("```"):
            flush()
            lang = stripped[3:].strip()
            body = []
            i += 1
            while i < len(lines) and not lines[i].strip().startswith("```"):
                body.append(lines[i])
                i += 1
            cls = f' class="language-{html.escape(lang)}"' if re.fullmatch(r"[\w+-]+", lang or "") else ""
            out.append(f"<pre><code{cls}>{html.escape(chr(10).join(body))}</code></pre>")
            i += 1
            continue
        if m := re.match(r"^(#{1,6})\s+(.*)$", stripped):
            flush()
            n = len(m.group(1))
            out.append(f"<h{n}>{_inline(m.group(2), media)}</h{n}>")
            i += 1
            continue
        if re.fullmatch(r"-{3,}|\*{3,}", stripped):
            flush()
            out.append("<hr>")
            i += 1
            continue
        if m := re.fullmatch(r"!\[([^\]]*)\]\(([^)\s]+)\)", stripped):
            flush()
            src = _url(m.group(2), media)
            if src:
                out.append(f'<figure><img src="{html.escape(src)}" alt="{html.escape(m.group(1))}" loading="lazy"></figure>')
            i += 1
            continue
        if stripped.startswith(">"):
            flush()
            quote = []
            while i < len(lines) and lines[i].strip().startswith(">"):
                quote.append(lines[i].strip()[1:].strip())
                i += 1
            out.append(f"<blockquote>{render(chr(10).join(quote), media)}</blockquote>")
            continue
        bullet = re.match(r"^[-*]\s+(.*)$", stripped)
        number = re.match(r"^\d+[.)]\s+(.*)$", stripped)
        if bullet or number:
            flush()
            tag = "ul" if bullet else "ol"
            pat = r"^[-*]\s+(.*)$" if bullet else r"^\d+[.)]\s+(.*)$"
            items: list[str] = []
            while i < len(lines) and lines[i].strip():
                m = re.match(pat, lines[i].strip())
                if m:
                    items.append(m.group(1))
                elif items and lines[i].startswith((" ", "\t")):
                    items[-1] += " " + lines[i].strip()   # continuation line
                else:
                    break
                i += 1
            out.append(f"<{tag}>" + "".join(f"<li>{_inline(t, media)}</li>" for t in items) + f"</{tag}>")
            continue
        para.append(stripped)
        i += 1
    flush()
    return "\n".join(out)
