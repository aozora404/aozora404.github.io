# aozora404.github.io

My personal site, in English and Japanese. Plain HTML and CSS, built by a small Python script
(stdlib only) and published to GitHub Pages by a GitHub Actions workflow.

## Commands
- `just build`: build into `_site/`. Fails if a page is missing in one language or an internal
  link is broken.
- `just preview`: build, then serve `_site/` on port 8000.

## Editing
- Pages: `pages/en/<name>.html` and `pages/ja/<name>.html` (both, always). The first lines hold
  metadata: `<!-- title: ... -->`, optional `<!-- nav: 2 -->` (position in the menu) and
  `<!-- description: ... -->`. Other HTML comments are notes to yourself; they are not published.
  `pages/en/about.html` is published at `/about/`, the Japanese one at `/ja/about/`.
- Projects: add an entry to `projects.json`; it shows up wherever a page says `{{projects}}`.
- Look: `static/style.css` (light and dark). Page frame: `layout.html`. UI strings: `strings.json`.
- Custom domain later: set `"url"` and `"domain"` in `site.json` (the build writes `CNAME`), then
  point the domain's DNS at GitHub Pages and set it in the repo's Pages settings.

## Publishing
Forgejo `shelves/site` push-mirrors to GitHub `aozora404/aozora404.github.io`. Every push to
`main` there runs `.github/workflows/pages.yml`: build, upload `_site/`, deploy.
