# site (雨宮製作所 · Amemiya Works)

Shelves project: `site` (resume it first). README.md explains the pieces and how content is published.

- Content comes from home at request time: `content/site.<lang>.md` (name, interface text, footer),
  `content/pages/*.<lang>.md` and `content/<section>/` folders; the projects are the `projects` section.
  Nothing outside `content/` is read. The menu builds itself.
  Every item needs every language (en, ja); the feed leaves out anything that doesn't.
- `public/assets/routes.js` is shared by the app and the worker: change addresses there only.
- No frameworks, no external CDNs or trackers; feed is stdlib Python, app is plain JS modules.
- `just deploy` makes changes public immediately. The shared key never goes into Shelves or git.

## Commands
Run `just` to list recipes. `just test` after every change; `just check` to see what's published.
