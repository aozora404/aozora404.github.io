// Routes, page metadata and UI strings, shared by the app (browser) and the edge worker,
// so both always agree on which addresses exist and what they are called.
//
//   /               /ja/               page "index" (home)
//   /<slug>/        /ja/<slug>/        any other page from content/pages
//   /projects/      /ja/projects/      the project list
//   /projects/<id>/ /ja/projects/<id>/ one project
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
  return null;
}

export function pathFor(lang, kind, id = null) {
  const base = lang === DEFAULT_LANG ? "/" : `/${lang}/`;
  if (kind === "projects") return `${base}projects/`;
  if (kind === "project") return `${base}projects/${id}/`;
  return id === "index" ? base : `${base}${id}/`;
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
  const s = STRINGS[route.lang];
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
  const project = feed.projects.find((p) => p.id === route.id);
  if (!project) return fallback;
  const t = project[route.lang];
  return { found: true, title: `${t.title} — ${name}`, description: t.summary || name, image: project.image };
}

/** Menu entries: pages that set `nav`, plus Projects at position 2. */
export function navItems(feed, lang) {
  const items = Object.entries(feed.pages)
    .filter(([, p]) => p.nav != null)
    .map(([id, p]) => ({ order: p.nav, href: pathFor(lang, "page", id), label: id === "index" ? STRINGS[lang].homeNav : p[lang].title, route: { kind: "page", id } }));
  items.push({ order: 2, href: pathFor(lang, "projects"), label: STRINGS[lang].projects, route: { kind: "projects" } });
  return items.sort((a, b) => a.order - b.order);
}
