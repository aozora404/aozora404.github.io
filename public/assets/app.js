// The site app: renders every page from the feed that home publishes.
// The edge worker embeds the feed in the page (#boot); without it (home was down, or a
// stale tab) the app fetches /api/site.json and shows the maintenance screen until home answers.

import { BOTH_NAMES, LANGS, STRINGS, entryOf, featured, navItems, parse, pathFor, refine, resolve, siteName, strings } from "./routes.js";

const RETRY_MS = 30_000;          // maintenance: try home again this often
const REFRESH_MS = 5 * 60_000;    // refresh the feed in the background after this long

const app = document.getElementById("app");
let feed = null;
let fetchedAt = 0;
let retryTimer = null;

const LOGO_PATH = "M5.66 0 50.91 -45.25 141.42 -45.25 186.68 0 141.42 45.25 50.91 45.25ZM-5.66 0 -50.91 -45.25 -141.42 -45.25 -186.68 0 -141.42 45.25 -50.91 45.25ZM0 -5.66 64 -69.66 0 -133.66 -64 -69.66ZM0 5.66 45.25 50.91 0 96.17 -45.25 50.91Z";
const logo = (cls = "") => `<svg class="${cls}" viewBox="-189.88 -136.86 379.75 236.22" aria-hidden="true"><path d="${LOGO_PATH}" fill="currentColor"/></svg>`;

const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);

async function loadFeed() {
  const res = await fetch("/api/site.json", { signal: AbortSignal.timeout(8000), cache: "no-store" });
  if (!res.ok) throw new Error(`feed: ${res.status}`);
  feed = await res.json();
  fetchedAt = Date.now();
}

function currentLang() {
  const first = location.pathname.split("/")[1];
  return LANGS.includes(first) ? first : LANGS[0];
}

// ---------------------------------------------------------------- views

function header(lang, route) {
  const nav = feed
    ? navItems(feed, lang).map((n) => {
        const here = route && n.route.kind === route.kind && n.route.id === route.id
          || (route?.kind === "entry" && n.route.kind === "section" && route.id.split("/")[0] === n.route.id);
        return `<a href="${n.href}"${here ? ' aria-current="page"' : ""}>${esc(n.label)}</a>`;
      }).join("")
    : "";
  const others = LANGS.filter((l) => l !== lang).map((l) => {
    const href = route && route.kind !== "missing" ? pathFor(l, route.kind, route.id) : pathFor(l, "page", "index");
    return `<a href="${href}" hreflang="${l}" lang="${l}">${esc(strings(feed, l).language)}</a>`;
  }).join(" ");
  const name = feed ? siteName(feed, lang) : BOTH_NAMES;
  return `<header class="site-header">
    <a class="site-name" href="${pathFor(lang, "page", "index")}">${logo()}<span>${esc(name)}</span></a>
    <nav>${nav}</nav>
    <div class="lang-switch">${others}</div>
  </header>`;
}

function footer(lang) {
  const name = feed ? siteName(feed, lang) : BOTH_NAMES;
  const extra = feed?.footer?.[lang] || "";            // the body of content/site.<lang>.md
  return `<footer class="site-footer">${extra}<p>© ${new Date().getFullYear()} ${esc(name)}</p></footer>`;
}

const tagList = (tags) => (tags.length ? `<ul class="tags">${tags.map((x) => `<li>${esc(x)}</li>`).join("")}</ul>` : "");

// a section's entries: cards (picture, summary, tags) or a plain list (summary, date)
function entryList(sec, id, lang, limit = Infinity) {
  const entries = sec.entries.slice(0, limit);
  const href = (e) => pathFor(lang, "entry", `${id}/${e.id}`);
  if (sec.layout === "cards") {
    return `<div class="projects">${entries.map((e) => {
      const t = e[lang];
      const img = e.image ? `<img src="${esc(e.image)}" alt="" loading="lazy">` : "";
      return `<a class="project" href="${href(e)}">${img}<div><h3>${esc(t.title)}</h3>
        ${t.summary ? `<p>${esc(t.summary)}</p>` : ""}${tagList(e.tags)}</div></a>`;
    }).join("")}</div>`;
  }
  return `<ul class="entries">${entries.map((e) => {
    const t = e[lang];
    const date = e.date ? `<time datetime="${esc(e.date)}">${esc(e.date)}</time>` : "";
    return `<li><a href="${href(e)}"><h3>${esc(t.title)}</h3>
      ${t.summary ? `<p>${esc(t.summary)}</p>` : ""}</a>${date}</li>`;
  }).join("")}</ul>`;
}

const views = {
  page(route) {
    const page = feed.pages[route.id][route.lang];
    const s = strings(feed, route.lang);
    if (route.id === "index") {
      // laid out like the business card: affiliation, the name in capitals, its reading, then a word
      const m = page.meta || {};
      const [institution, ...units] = (m.affiliation || "").split("|").map((x) => x.trim()).filter(Boolean);
      const affiliation = institution
        ? `<p class="affiliation"><span class="institution">${esc(institution)}</span>${units.map((u) => `<span>${esc(u)}</span>`).join("")}</p>`
        : "";
      const name = page.title.split(/\s+/).map((w) => `<span>${esc(w)}</span>`).join("");
      const f = /^(no|false|off|hide|hidden|none)$/i.test(m.featured || "") ? null : featured(feed, route.lang);
      const more = f ? pathFor(route.lang, "section", f.id) : "";
      return `<section class="card">${affiliation}
        <h1 class="name" lang="en">${name}</h1>
        ${m.kana ? `<p class="kana" lang="ja">${esc(m.kana)}</p>` : ""}
        <div class="intro">${page.html}${f ? `<p><a class="button" href="${more}">${esc(s.seeProjects)}</a></p>` : ""}</div></section>
        ${f && f.section.entries.length ? `<h2>${esc(f.section[route.lang].title)}</h2>${entryList(f.section, f.id, route.lang, 3)}
        ${f.section.entries.length > 3 ? `<p><a href="${more}">${esc(s.allProjects)} →</a></p>` : ""}` : ""}`;
    }
    return `<article class="prose"><h1>${esc(page.title)}</h1>${page.html}</article>`;
  },
  section(route) {
    const sec = feed.sections[route.id];
    const t = sec[route.lang];
    const s = strings(feed, route.lang);
    const list = sec.entries.length ? entryList(sec, route.id, route.lang) : `<p class="meta">${esc(s.sectionEmpty)}</p>`;
    return `<article class="prose section${sec.layout === "cards" ? " cards" : ""}"><h1>${esc(t.title)}</h1>${t.html}${list}</article>`;
  },
  entry(route) {
    const { section, sectionData, entry } = entryOf(feed, route.id);
    const t = entry[route.lang];
    return `<article class="prose entry">
      <p class="back"><a href="${pathFor(route.lang, "section", section)}">← ${esc(sectionData[route.lang].title)}</a></p>
      <h1>${esc(t.title)}</h1>${entry.date ? `<p class="meta"><time datetime="${esc(entry.date)}">${esc(entry.date)}</time></p>` : ""}
      ${tagList(entry.tags)}${entry.image ? `<figure><img src="${esc(entry.image)}" alt=""></figure>` : ""}
      ${t.html}</article>`;
  },
  notFound(lang) {
    const s = strings(feed, lang);
    return `<section class="center"><p class="big">404</p><h1>${esc(s.notFoundTitle)}</h1>
      <p>${esc(s.notFound)} <a href="${pathFor(lang, "page", "index")}">${esc(s.home)}</a></p></section>`;
  },
  maintenance(lang) {
    // both languages: the visitor may have arrived from either
    const order = [lang, ...LANGS.filter((l) => l !== lang)];
    return `<section class="center maintenance">
      ${logo("mark")}
      ${order.map((l, i) => `<div lang="${l}"${i ? ' class="secondary"' : ""}><h1>${esc(STRINGS[l].maintenanceTitle)}</h1><p>${esc(STRINGS[l].maintenance)}</p></div>`).join("")}
      <p class="meta">${esc(STRINGS[lang].retrying)}</p></section>`;
  },
};

// ---------------------------------------------------------------- render

function setMeta(lang, title, description) {
  document.documentElement.lang = lang;
  document.title = title;
  let m = document.querySelector('meta[name="description"]');
  if (!m) document.head.append(m = Object.assign(document.createElement("meta"), { name: "description" }));
  m.content = description;
}

function render() {
  const lang = currentLang();
  if (!feed) {
    setMeta(lang, BOTH_NAMES, STRINGS[lang].maintenanceTitle);
    app.innerHTML = header(lang, null) + `<main>${views.maintenance(lang)}</main>` + footer(lang);
    return;
  }
  let route = parse(location.pathname);
  if (route?.redirect) {
    history.replaceState(null, "", route.redirect + location.search + location.hash);
    route = parse(route.redirect);
  }
  route = refine(feed, route);
  const info = route ? resolve(feed, route) : null;
  let body;
  if (info?.found) {
    body = views[route.kind](route);
    setMeta(route.lang, info.title, info.description);
  } else {
    body = views.notFound(lang);
    setMeta(lang, `404 — ${siteName(feed, lang)}`, strings(feed, lang).notFound);
    route = route ? { ...route, kind: "missing" } : null;
  }
  app.innerHTML = header(route?.lang ?? lang, route) + `<main>${body}</main>` + footer(route?.lang ?? lang);
}

async function tryHome() {
  clearTimeout(retryTimer);
  try {
    await loadFeed();
    render();
  } catch {
    render();                                   // maintenance screen
    retryTimer = setTimeout(tryHome, RETRY_MS);
  }
}

// ---------------------------------------------------------------- navigation

document.addEventListener("click", (e) => {
  const a = e.target.closest("a[href]");
  if (!a || e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey || a.target) return;
  const url = new URL(a.href, location.href);
  if (url.origin !== location.origin || url.pathname.startsWith("/media/") || url.pathname.startsWith("/assets/")) return;
  e.preventDefault();
  if (url.pathname !== location.pathname) history.pushState(null, "", url.pathname + url.search + url.hash);
  render();
  window.scrollTo(0, 0);
  if (feed && Date.now() - fetchedAt > REFRESH_MS) loadFeed().then(render, () => {});   // quietly keep up to date
});

window.addEventListener("popstate", render);

// ---------------------------------------------------------------- start

const boot = document.getElementById("boot");
if (boot) {
  feed = JSON.parse(boot.textContent);
  fetchedAt = Date.now();
  render();
} else {
  tryHome();
}
