# site — 雨宮製作所 · Amemiya Works

The site's name is per language: 雨宮製作所 (ja), Amemiya Works (en); `NAME` in feed/server.py.
Address: https://amemiya-h.com (www redirects there). aozora404 stays as the GitHub handle and
the worker's name; its workers.dev address is turned off.

A single-page site served by Cloudflare that fills itself from what home publishes.
When home is down, visitors see a maintenance screen that recovers on its own.

```
visitor / link-preview crawler
        │
        ▼
Cloudflare Worker (edge/worker.js) ── /assets/* ──► the app (public/assets: shell, app.js, style.css)
        │  page addresses: fills in title + preview tags, embeds the feed, 404 / 503
        │  /api/site.json, /media/*: proxied
        ▼
Tailscale Funnel :10000 ──► site-feed on home (feed/server.py, 127.0.0.1:8794)
                                reads content/ (pages, sections, site text): nothing else
```

## Publishing something
Everything is plain Markdown in `content/`, read on every request: save a file and the site shows
it within about 30 seconds, no deploy. Every item needs both languages (`.en.md` and `.ja.md`).
Nothing outside `content/` is ever served.

- **A page:** `content/pages/<slug>.en.md` and `<slug>.ja.md`, front matter `title`, `description`.
  `index` is the home page (also `kana`, `affiliation`, and `featured`: the section whose first three
  entries it shows, default `projects`, `no` for none). Page images go in `content/media/`.
- **A section** (a group of pages, e.g. ideas, notes, talks): a folder `content/<section>/` with
  ```
  index.en.md / index.ja.md    title, description, nav, layout (list or cards); the body is the
                               intro above the entries
  <slug>.en.md / <slug>.ja.md  an entry at /<section>/<slug>/: title, summary, and optionally
                                 date: 2026-11-30   newest first, shown
                                 order: 10          a fixed position, before the dated ones
                                 tags: Python, games
                                 image: cover.png   on its card, its page and its link preview
                                 draft: yes         hidden
  *.png ...                    images for its entries: ![alt](photo.png)
  ```
  The section gets one menu entry and a page listing its entries.
- **A project** is an entry of the `projects` section (`layout: cards`): add
  `content/projects/<id>.en.md` and `.ja.md` with title, summary, order, tags and, if you like, an
  image beside them. Links go in the body as Markdown. Tags, order and image can sit in just the
  English file; the first language that has one wins.
- **The menu builds itself:** the home page, every page and every section. `nav: 3` in
  front matter sets the position, `nav: no` leaves an item out; items without a number follow the
  numbered ones, A to Z.
- **The site's own text:** `content/site.en.md` and `site.ja.md`. Front matter: `name` (the site's
  name) and every interface label ("See my projects", the 404 text...); delete a line
  to get the built-in text back. The body, if any, appears in the footer. The maintenance screen
  keeps its built-in text: it only shows when home (and so this file) can't be reached.
- Markdown is a small strict subset (headings, paragraphs, lists, quotes, code, links, images,
  bold/italic); raw HTML shows as text. `just check` lists what is published and what was left out.

## Commands
`just` lists them: `check`, `test`, `dev` (whole site locally against home's feed), `deploy`,
`key` (rotate the shared key), `fonts` (fetch the typeface), `og` (re-render the default preview image).

## Look
Paper, ink and Source Serif 4, after the business card: small-caps affiliation, the name in
capitals with its reading, the logo's pieces as pale shapes cut off at the right edge (one static
composition on every page: same size and place, scrolls with the page). Light and dark. The home page's
`affiliation` (lines split by ` | `, first = institution) and `kana` come from
`content/pages/index.<lang>.md`. Logo: constructed exactly by `tools/logo.py` (square sides 1 and √2, hexagon edges 1 and √2, gaps 1/8); the path is in `public/assets/logo.svg`, `favicon.svg`, app.js, shell.html and tools/og.html.

## Pieces
- `feed/`: site-feed, stdlib Python. `/healthz`, `/v1/site.json`, `/v1/media/<id>/<file>`;
  `/v1/` needs the shared key (`X-Site-Key`, from `~/.config/site-feed/key`). Service
  `site-feed` in platform-home/services.toml.
- `public/assets/routes.js`: addresses, titles and UI strings, shared by app and worker.
- `edge/worker.js`: the Cloudflare Worker. `HOME_URL` in wrangler.jsonc; `SITE_KEY` is a secret.
- `tools/guard.py`: deploys are recorded as home's (`just deploy`, `just key`). Service `site-guard`
  (daily 05:17) raises an urgent alarm through Shelves/Aide if Cloudflare shows a deployment home
  didn't make (someone else has the token: revoke it, make a new one, `just key`), then redeploys
  from this folder so tampering lasts a day at most. The token has no expiry on purpose: an expired
  token would stop that repair. A rollback you do in the dashboard yourself will also alarm.
  It guards the tabletop's `play` Worker the same way (`--worker play`; lan-tabletop's
  `just play-deploy` / `just play-secret` go through it), with its own record of deployments.
- Addresses: English at `/`, Japanese at `/ja/`; `/<page>/`, `/<section>/`, `/<section>/<slug>/`
  (so a project is `/projects/<id>/`).
  Unknown addresses get a real 404; home down gives 503 + `Retry-After` (search engines wait).

## One-time setup (home)
1. Cloudflare: create an API token from the "Edit Cloudflare Workers" template and save it as
   `CLOUDFLARE_API_TOKEN=...` in `~/.config/site-feed/cloudflare.env` (chmod 600). Add
   `CLOUDFLARE_ACCOUNT_ID=...` too if the token can see more than one account.
2. `just fonts && just og` (typeface and preview image; not fetched at deploy time).
3. `just deploy` once (creates the worker; on first use Cloudflare asks for a workers.dev subdomain
   in the dashboard), then `just key`.
4. `python3 ~/aozora/projects/platform-home/platformctl.py apply --yes` (starts site-feed).
5. `sudo tailscale funnel --bg --https=10000 http://127.0.0.1:8794`
6. Open `https://amemiya-h.com`.

The domains are declared in `wrangler.jsonc` (`routes`, custom domains), not in the dashboard, so
every deploy, including site-guard's daily one, puts them back. Adding or changing a domain needs
the token's "Workers Routes: Edit" permission on the amemiya-h.com zone; plain deploys don't.
