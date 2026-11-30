// node --test edge/routes.test.js   (routes are shared by the app and the worker)
import assert from "node:assert/strict";
import { test } from "node:test";
import { featured, navItems, parse, pathFor, refine, resolve, siteName, strings } from "../public/assets/routes.js";

test("parse", () => {
  assert.deepEqual(parse("/"), { lang: "en", kind: "page", id: "index" });
  assert.deepEqual(parse("/ja/"), { lang: "ja", kind: "page", id: "index" });
  assert.deepEqual(parse("/about/"), { lang: "en", kind: "page", id: "about" });
  assert.deepEqual(parse("/ja/projects/"), { lang: "ja", kind: "page", id: "projects" });          // a section, after refine
  assert.deepEqual(parse("/projects/lan-tabletop/"), { lang: "en", kind: "entry", id: "projects/lan-tabletop" });
  assert.deepEqual(parse("/about"), { redirect: "/about/" });
  assert.deepEqual(parse("/en/projects/"), { redirect: "/projects/" });
  assert.deepEqual(parse("/ideas/tea/"), { lang: "en", kind: "entry", id: "ideas/tea" });
  assert.deepEqual(parse("/ja/ideas/tea/"), { lang: "ja", kind: "entry", id: "ideas/tea" });
  for (const bad of ["/index/", "/a/index/", "/a/b/c/", "/projects/x/y/", "/Caps/", "/../", "/ja/ja/x/y/"]) assert.equal(parse(bad), null, bad);
});

test("pathFor round-trips", () => {
  for (const [lang, kind, id] of [["en", "page", "index"], ["ja", "page", "about"], ["ja", "entry", "ideas/tea"], ["en", "entry", "projects/x"]]) {
    assert.deepEqual(parse(pathFor(lang, kind, id)), { lang, kind, id });
  }
  assert.equal(pathFor("ja", "section", "projects"), "/ja/projects/");
});

test("site name per language", () => {
  const feed = { site: { name: { en: "Amemiya Works", ja: "雨宮製作所" } }, pages: { index: { en: { title: "Hi" }, ja: { title: "やあ" } } } };
  assert.equal(siteName(feed, "ja"), "雨宮製作所");
  assert.equal(resolve(feed, parse("/")).title, "Hi — Amemiya Works");
  assert.equal(resolve(feed, parse("/ja/")).title, "やあ — 雨宮製作所");
  assert.equal(siteName({ site: { name: "one" } }, "ja"), "one");
});

const FEED = {
  site: { name: "s" },
  strings: { ja: { seeProjects: "作品を見る" } },
  pages: {
    index: { nav: null, en: { title: "Hi", meta: {} }, ja: { title: "やあ", meta: {} } },
    about: { nav: 3, en: { title: "About" }, ja: { title: "自己紹介" } },
    secret: { nav: false, en: { title: "Secret" }, ja: { title: "秘密" } },
    zines: { nav: null, en: { title: "Zines" }, ja: { title: "ジン" } },
  },
  sections: {
    ideas: { nav: null, layout: "list", en: { title: "Ideas", description: "d" }, ja: { title: "アイデア", description: "説明" },
             entries: [{ id: "tea", date: "2026-11-30", tags: [], image: null, en: { title: "Tea", summary: "s" }, ja: { title: "茶", summary: "要" } }] },
    projects: { nav: 2, layout: "cards", en: { title: "Projects" }, ja: { title: "作品" },
                entries: [{ id: "p", order: 10, tags: ["Python"], image: "/media/_site-projects/a.png",
                            en: { title: "P", summary: "sum" }, ja: { title: "ピ", summary: "要" } }] },
  },
};

test("sections and entries", () => {
  const sec = refine(FEED, parse("/ideas/"));
  assert.equal(sec.kind, "section");
  assert.equal(resolve(FEED, sec).title, "Ideas — s");
  assert.equal(refine(FEED, parse("/about/")).kind, "page");                 // a page keeps its name
  assert.equal(resolve(FEED, parse("/ja/ideas/tea/")).title, "茶 — s");
  assert.equal(resolve(FEED, parse("/ideas/nope/")).found, false);
  assert.equal(resolve(FEED, refine(FEED, parse("/nothing/"))).found, false);
});

test("projects are a section; an entry's image is its link preview", () => {
  assert.equal(resolve(FEED, refine(FEED, parse("/ja/projects/"))).title, "作品 — s");
  assert.equal(resolve(FEED, parse("/ja/projects/p/")).title, "ピ — s");
  assert.equal(resolve(FEED, parse("/projects/p/")).image, "/media/_site-projects/a.png");
  assert.equal(resolve(FEED, parse("/ideas/tea/")).image, null);
  assert.equal(resolve(FEED, parse("/projects/q/")).found, false);
  assert.equal(featured(FEED, "en").id, "projects");
  const other = { ...FEED, pages: { ...FEED.pages, index: { en: { title: "Hi", meta: { featured: "ideas" } } } } };
  assert.equal(featured(other, "en").id, "ideas");
  assert.equal(featured({ ...FEED, sections: {} }, "en"), null);
});

test("menu builds itself; nav orders or hides", () => {
  const labels = navItems(FEED, "en").map((n) => n.label);
  assert.deepEqual(labels, ["Home", "Projects", "About", "Ideas", "Zines"]);   // numbered, then A-Z; secret hidden
  assert.equal(navItems(FEED, "ja").find((n) => n.route.id === "projects").label, "作品");
});

test("interface text: site file over the defaults", () => {
  assert.equal(strings(FEED, "ja").seeProjects, "作品を見る");
  assert.equal(strings(FEED, "en").seeProjects, "See my projects");
  assert.equal(strings(null, "en").seeProjects, "See my projects");
});
