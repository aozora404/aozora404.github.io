// Routes, page metadata and UI strings, shared by the app (browser) and the edge worker,
// so both always agree on which addresses exist and what they are called.
//
//   /               /ja/               page "index" (home)
//   /<slug>/        /ja/<slug>/        any other page from content/pages, or a section's list
//   /<sec>/<slug>/  /ja/<sec>/<slug>/  an entry of section <sec> (content/<sec>/<slug>.<lang>.md)
//   /projects/      /ja/projects/      the project list
//   /projects/<id>/ /ja/projects/<id>/ one project
// Interface text: STRINGS below are the built-in defaults; content/site.<lang>.md overrides any of
// them through the feed (strings()), except where there is no feed (maintenance, the bare shell).
// English has no prefix; every other language is /<lang>/. Addresses end in "/".

export const LANGS = ["en", "ja"];
export const DEFAULT_LANG = LANGS[0];
const SEGMENT = /^[a-z0-9][a-z0-9-]{0,62}$/;

export const STRINGS = {
  en: {
    language: "English",
    homeNav: "Home",
    projects: "Projects",
    projectsLead: "Things I've built.",
    seeProjects: "See my projects",
    allProjects: "All projects",
    back: "← All projects",
    updated: "Updated",
    links: "Links",
    notFoundTitle: "Sky not found.",
    notFound: "This page drifted off somewhere.",
    home: "Back to the home page",
    maintenanceTitle: "Under maintenance",
    maintenance: "The server behind this site is resting for a moment. This page will come back by itself.",
    retrying: "Checking again shortly…",
    noscript: "This site needs JavaScript.",
    sectionEmpty: "Nothing here yet.",
  },
  ja: {
    language: "日本語",
    homeNav: "ホーム",
    projects: "プロジェクト",
    projectsLead: "これまでに作ったもの。",
    seeProjects: "プロジェクトを見る",
    allProjects: "すべてのプロジェクト",
    back: "← プロジェクト一覧",
    updated: "更新",
    links: "リンク",
    notFoundTitle: "空が見つかりません。",
    notFound: "このページはどこかへ流れていきました。",
    home: "ホームへ戻る",
    maintenanceTitle: "メンテナンス中",
    maintenance: "このサイトを支えるサーバーが少し休んでいます。復旧すると自動で表示されます。",
    retrying: "まもなく再確認します…",
    noscript: "このサイトには JavaScript が必要です。",
    sectionEmpty: "まだ何もありません。",
  },
};

/** Parse a pathname. Returns null for addresses that can never exist,
 *  {redirect} when only the trailing slash is missing, else {lang, kind, id}. */
export function parse(pathname) {
  let parts = pathname.split("/").filter(Boolean);
  if (!pathname.endsWith("/")) return parse(pathname + "/") ? { redirect: pathname + "/" } : null;
  if (parts[0] === DEFAULT_LANG) return { redirect: "/" + parts.slice(1).map((p) => p + "/").join("") };
  let lang = DEFAULT_LANG;
  if (parts.length && LANGS.includes(parts[0]) && parts[0] !== DEFAULT_LANG) lang = parts.shift();
  if (!parts.every((p) => SEGMENT.test(p))) return null;
  if (parts.length === 0) return { lang, kind: "page", id: "index" };
  if (parts[0] === "projects") {
    if (parts.length === 1) return { lang, kind: "projects", id: null };
    if (parts.length === 2) return { lang, kind: "project", id: parts[1] };
    return null;
  }
  if (parts.length === 1 && parts[0] !== "index") return { lang, kind: "page", id: parts[0] };
  if (parts.length === 2 && parts[1] !== "index") return { lang, kind: "entry", id: `${parts[0]}/${parts[1]}` };
  return null;
}

/** A one-segment address is a page if one exists, else a section of that name. */
export function refine(feed, route) {
  if (route?.kind === "page" && !feed.pages[route.id] && feed.sections?.[route.id]) return { ...route, kind: "section" };
  return route;
}

/** Interface text for a language: content/site.<lang>.md over the built-in defaults. */
export function strings(feed, lang) {
  return { ...STRINGS[lang], ...(feed?.strings?.[lang] || {}) };
}

/** An entry of a section, from its route id "section/slug". */
export function entryOf(feed, id) {
  const [sec, slug] = id.split("/");
  const section = feed.sections?.[sec];
  return section ? { section: sec, sectionData: section, entry: section.entries.find((e) => e.id === slug) } : null;
}

export function pathFor(lang, kind, id = null) {
  const base = lang === DEFAULT_LANG ? "/" : `/${lang}/`;
  if (kind === "projects") return `${base}projects/`;
  if (kind === "project") return `${base}projects/${id}/`;
  return id === "index" ? base : `${base}${id}/`;   // page, section ("ideas"), entry ("ideas/x")
}

/** The site's name in a language (the feed gives one per language, or one for all). */
export function siteName(feed, lang) {
  const n = feed.site.name;
  return typeof n === "string" ? n : n[lang] ?? Object.values(n)[0];
}

/** Both names, for places that serve every language at once (maintenance, the bare shell). */
export const BOTH_NAMES = "雨宮製作所 · Amemiya Works";

/** What a route shows, given the feed: {found, title, description, image}. */
export function resolve(feed, route) {
  const name = siteName(feed, route.lang);
  const s = strings(feed, route.lang);
  const home = feed.pages.index?.[route.lang];
  const fallback = { found: false, title: `404 — ${name}`, description: home?.description || name, image: null };
  if (route.kind === "page") {
    const page = feed.pages[route.id]?.[route.lang];
    if (!page) return fallback;
    const title = `${page.title} — ${name}`;   // home: the person's name first, for search
    return { found: true, title, description: page.description || home?.description || name, image: null };
  }
  if (route.kind === "projects") {
    return { found: true, title: `${s.projects} — ${name}`, description: s.projectsLead, image: null };
  }
  if (route.kind === "section") {
    const t = feed.sections?.[route.id]?.[route.lang];
    if (!t) return fallback;
    return { found: true, title: `${t.title} — ${name}`, description: t.description || home?.description || name, image: null };
  }
  if (route.kind === "entry") {
    const e = entryOf(feed, route.id)?.entry;
    if (!e) return fallback;
    const t = e[route.lang];
    return { found: true, title: `${t.title} — ${name}`, description: t.summary || home?.description || name, image: null };
  }
  const project = feed.projects.find((p) => p.id === route.id);
  if (!project) return fallback;
  const t = project[route.lang];
  return { found: true, title: `${t.title} — ${name}`, description: t.summary || name, image: project.image };
}

/** Menu entries, built from the content: the home page, Projects, every page and every section.
 *  `nav: <number>` in their front matter orders them, `nav: no` leaves one out; unnumbered ones
 *  follow the numbered ones, alphabetically. Projects sits at 2 unless site.<lang>.md sets
 *  `projects_nav`. */
export function navItems(feed, lang) {
  const s = strings(feed, lang);
  const items = [];
  for (const [id, p] of Object.entries(feed.pages)) {
    if (p.nav === false || !p[lang]) continue;
    items.push({ order: p.nav ?? (id === "index" ? 1 : null), href: pathFor(lang, "page", id),
                 label: id === "index" ? s.homeNav : p[lang].title, route: { kind: "page", id } });
  }
  for (const [id, sec] of Object.entries(feed.sections || {})) {
    if (sec.nav === false || !sec[lang]) continue;
    items.push({ order: sec.nav, href: pathFor(lang, "section", id), label: sec[lang].title, route: { kind: "section", id } });
  }
  const projectsNav = s.projectsNav;
  if (!(typeof projectsNav === "string" && /^(no|false|off|hide|hidden|none)$/i.test(projectsNav))) {
    items.push({ order: projectsNav != null && /^\d+$/.test(String(projectsNav)) ? Number(projectsNav) : 2,
                 href: pathFor(lang, "projects"), label: s.projects, route: { kind: "projects" } });
  }
  const key = (n) => (n.order == null ? Infinity : n.order);
  return items.sort((a, b) => key(a) - key(b) || a.label.localeCompare(b.label, lang));
}
