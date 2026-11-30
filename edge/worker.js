// Edge worker: everything a visitor or a link-preview crawler asks for goes through here,
// except /assets/* (the app's static files, served directly by Cloudflare).
//
//   /api/site.json        the feed, fetched from home (same origin: no CORS, home's address stays private)
//   /media/<id>/<file>    images from website/ folders on home
//   any page address      the app shell, with that page's title, description and preview tags
//                         filled in and the feed embedded, so the app renders without a second request.
//                         Unknown address -> 404. Home unreachable -> 503 + maintenance screen.
//
// Config: HOME_URL and CANONICAL_HOST (wrangler.jsonc vars), SITE_KEY (secret: `just key`).
// www.<CANONICAL_HOST> -> 301 to the same path on CANONICAL_HOST.

import { BOTH_NAMES, DEFAULT_LANG, LANGS, parse, pathFor, refine, resolve } from "../public/assets/routes.js";

const FEED_TTL_MS = 30_000;      // reuse a fetched feed this long within one worker instance
const HOME_TIMEOUT_MS = 3_000;   // after this, home counts as down
let memo = { at: 0, feed: null };

function homeFetch(env, path, init = {}) {
  return fetch(env.HOME_URL.replace(/\/$/, "") + path, {
    ...init,
    headers: { ...(init.headers || {}), "X-Site-Key": env.SITE_KEY || "" },
    signal: AbortSignal.timeout(HOME_TIMEOUT_MS),
  });
}

async function getFeed(env) {
  if (memo.feed && Date.now() - memo.at < FEED_TTL_MS) return memo.feed;
  const res = await homeFetch(env, "/v1/site.json");
  if (!res.ok) throw new Error(`home answered ${res.status}`);
  memo = { at: Date.now(), feed: await res.json() };
  return memo.feed;
}

const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
// JSON inside <script type="application/json">: escaping "<" means it can never close the tag
const scriptJson = (v) => JSON.stringify(v).replace(/</g, "\\u003c");

function headTags(origin, route, info) {
  const url = origin + pathFor(route.lang, route.kind, route.id);
  const image = origin + (info.image || "/assets/og.jpg");
  const tags = [
    `<meta name="description" content="${esc(info.description)}">`,
    `<meta property="og:type" content="${route.kind === "project" || route.kind === "entry" ? "article" : "website"}">`,
    `<meta property="og:title" content="${esc(info.title)}">`,
    `<meta property="og:description" content="${esc(info.description)}">`,
    `<meta property="og:image" content="${esc(image)}">`,
    `<meta property="og:locale" content="${route.lang === "ja" ? "ja_JP" : "en_US"}">`,
    `<meta name="twitter:card" content="summary_large_image">`,
  ];
  if (info.found) {
    tags.push(`<meta property="og:url" content="${esc(url)}">`, `<link rel="canonical" href="${esc(url)}">`);
    for (const l of LANGS) tags.push(`<link rel="alternate" hreflang="${l}" href="${esc(origin + pathFor(l, route.kind, route.id))}">`);
    tags.push(`<link rel="alternate" hreflang="x-default" href="${esc(origin + pathFor(DEFAULT_LANG, route.kind, route.id))}">`);
  } else {
    tags.push(`<meta name="robots" content="noindex">`);
  }
  return tags.join("\n  ");
}

async function page(request, env, route, origin) {
  const shell = await env.ASSETS.fetch(new URL("/assets/shell.html", origin));
  let feed = null;
  try {
    feed = await getFeed(env);
  } catch {
    // Home is down: the app shows the maintenance screen and retries on its own.
    const info = { found: false, title: BOTH_NAMES, description: "Under maintenance / メンテナンス中", image: null };
    return rewrite(shell, route?.lang || DEFAULT_LANG, info.title, headTags(origin, route || { lang: DEFAULT_LANG }, info), null,
      503, { "Retry-After": "300", "Cache-Control": "no-store" });
  }
  const lang = route?.lang || DEFAULT_LANG;
  route = refine(feed, route);                 // /<name>/ may be a section rather than a page
  const info = resolve(feed, route || { lang, kind: "missing", id: null });
  return rewrite(shell, lang, info.title, headTags(origin, route || { lang }, info), feed,
    info.found ? 200 : 404, { "Cache-Control": "public, max-age=0, must-revalidate" });
}

function rewrite(shell, lang, title, head, feed, status, headers) {
  let out = new HTMLRewriter()
    .on("html", { element: (e) => e.setAttribute("lang", lang) })
    .on("title", { element: (e) => e.setInnerContent(title) })
    .on("head", { element: (e) => e.append(head, { html: true }) });
  if (feed) out = out.on("body", { element: (e) => e.prepend(`<script id="boot" type="application/json">${scriptJson(feed)}</script>`, { html: true }) });
  const res = out.transform(shell);
  const h = new Headers(res.headers);
  h.set("Content-Type", "text/html; charset=utf-8");
  for (const k of ["ETag", "Last-Modified", "Content-Length"]) h.delete(k);   // they describe the shell, not this page
  for (const [k, v] of Object.entries(headers)) h.set(k, v);
  return new Response(res.body, { status, headers: h });
}

async function proxy(env, path, cacheSeconds) {
  try {
    const res = await homeFetch(env, path);
    const h = new Headers();
    for (const k of ["Content-Type", "ETag", "Content-Security-Policy", "X-Content-Type-Options"]) {
      if (res.headers.get(k)) h.set(k, res.headers.get(k));
    }
    h.set("Cache-Control", res.ok ? `public, max-age=${cacheSeconds}` : "no-store");
    return new Response(res.body, { status: res.ok ? 200 : res.status === 403 ? 502 : res.status, headers: h });
  } catch {
    return Response.json({ error: "home unreachable" }, { status: 503, headers: { "Cache-Control": "no-store" } });
  }
}

// Every response carries these: only the site's own scripts, styles, fonts and images; no framing,
// no MIME sniffing. HSTS on the real address only (not on local dev).
const CSP = "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; font-src 'self'; " +
  "connect-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'";
const SECURITY_HEADERS = {
  "Content-Security-Policy": CSP,
  "X-Content-Type-Options": "nosniff",
  "X-Frame-Options": "DENY",
  "Referrer-Policy": "strict-origin-when-cross-origin",
  "Cross-Origin-Opener-Policy": "same-origin",
};

export default {
  async fetch(request, env) {
    const res = await handle(request, env);
    const out = new Response(res.body, res);   // copy: redirect/asset headers are immutable
    for (const [k, v] of Object.entries(SECURITY_HEADERS)) if (!out.headers.has(k)) out.headers.set(k, v);
    const url = new URL(request.url);
    if (env.CANONICAL_HOST && url.protocol === "https:" && url.hostname === env.CANONICAL_HOST) {
      out.headers.set("Strict-Transport-Security", "max-age=15552000");
    }
    return out;
  },
};

async function handle(request, env) {
  const url = new URL(request.url);
  const path = url.pathname;
  if (env.CANONICAL_HOST && url.hostname === "www." + env.CANONICAL_HOST) {
    return Response.redirect(`https://${env.CANONICAL_HOST}${path}${url.search}`, 301);
  }
  if (request.method !== "GET" && request.method !== "HEAD") {
    return new Response("Method not allowed", { status: 405, headers: { Allow: "GET, HEAD" } });
  }
  if (path === "/api/site.json") return proxy(env, "/v1/site.json", 30);
  if (path.startsWith("/media/")) return proxy(env, "/v1" + path, 3600);
  if (path === "/robots.txt") {
    return new Response(`User-agent: *\nAllow: /\n`, { headers: { "Content-Type": "text/plain" } });
  }
  if (/\.[a-z0-9]{1,5}$/i.test(path)) return new Response("Not found", { status: 404 });  // stray files: /favicon.ico, /wp-login.php ...

  const route = parse(path);
  if (route?.redirect) return Response.redirect(new URL(route.redirect + url.search, url.origin), 301);
  return page(request, env, route, url.origin);
}
