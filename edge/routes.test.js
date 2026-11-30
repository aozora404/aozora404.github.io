// node --test edge/routes.test.js   (routes are shared by the app and the worker)
import assert from "node:assert/strict";
import { test } from "node:test";
import { navItems, parse, pathFor, refine, resolve, siteName, strings } from "../public/assets/routes.js";

test("parse", () => {
  assert.deepEqual(parse("/"), { lang: "en", kind: "page", id: "index" });
  assert.deepEqual(parse("/ja/"), { lang: "ja", kind: "page", id: "index" });
  assert.deepEqual(parse("/about/"), { lang: "en", kind: "page", id: "about" });
  assert.deepEqual(parse("/ja/projects/"), { lang: "ja", kind: "projects", id: null });
  assert.deepEqual(parse("/projects/lan-tabletop/"), { lang: "en", kind: "project", id: "lan-tabletop" });
  assert.deepEqual(parse("/about"), { redirect: "/about/" });
  assert.deepEqual(parse("/en/projects/"), { redirect: "/projects/" });
  assert.deepEqual(parse("/ideas/tea/"), { lang: "en", kind: "entry", id: "ideas/tea" });
  assert.deepEqual(parse("/ja/ideas/tea/"), { lang: "ja", kind: "entry", id: "ideas/tea" });
  for (const bad of ["/index/", "/a/index/", "/a/b/c/", "/projects/x/y/", "/Caps/", "/../", "/ja/ja/x/y/"]) assert.equal(parse(bad), null, bad);
});

test("pathFor round-trips", () => {
  for (const [lang, kind, id] of [["en", "page", "index"], ["ja", "page", "about"], ["ja", "projects", null], ["en", "project", "x"], ["ja", "entry", "ideas/tea"]]) {
    assert.deepEqual(parse(pathFor(lang, kind, id)), { lang, kind, id });
  }
});

test("resolve", () => {
  const feed = {
    site: { name: "s" },
    pages: { index: { en: { title: "Hi", description: "d" }, ja: { title: "やあ", description: "説明" } } },
    projects: [{ id: "p", image: "/media/p/a.png", en: { title: "P", summary: "sum" }, ja: { title: "ピ", summary: "要" } }],
  };
  assert.equal(resolve(feed, parse("/")).title, "Hi — s");
  assert.equal(resolve(feed, parse("/ja/projects/p/")).title, "ピ — s");
  assert.equal(resolve(feed, parse("/projects/p/")).image, "/media/p/a.png");
  assert.equal(resolve(feed, parse("/projects/q/")).found, false);
  assert.equal(resolve(feed, parse("/about/")).found, false);
});

test("site name per language", () => {
  const feed = { site: { name: { en: "Amemiya Works", ja: "雨宮製作所" } }, pages: { index: { en: { title: "Hi" }, ja: { title: "やあ" } } }, projects: [] };
  assert.equal(siteName(feed, "ja"), "雨宮製作所");
  assert.equal(resolve(feed, parse("/")).title, "Hi — Amemiya Works");
  assert.equal(resolve(feed, parse("/ja/")).title, "やあ — 雨宮製作所");
  assert.equal(siteName({ site: { name: "one" } }, "ja"), "one");
});

const FEED = {
  site: { name: "s" },
  strings: { ja: { projects: "作品", projects_nav: "x" } },
  pages: {
    index: { nav: null, en: { title: "Hi" }, ja: { title: "やあ" } },
    about: { nav: 3, en: { title: "About" }, ja: { title: "自己紹介" } },
    secret: { nav: false, en: { title: "Secret" }, ja: { title: "秘密" } },
    zines: { nav: null, en: { title: "Zines" }, ja: { title: "ジン" } },
  },
  sections: {
    ideas: { nav: null, en: { title: "Ideas", description: "d" }, ja: { title: "アイデア", description: "説明" },
             entries: [{ id: "tea", date: "2026-11-30", en: { title: "Tea", summary: "s" }, ja: { title: "茶", summary: "要" } }] },
  },
  projects: [],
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

test("menu builds itself; nav orders or hides", () => {
  const labels = navItems(FEED, "en").map((n) => n.label);
  assert.deepEqual(labels, ["Home", "Projects", "About", "Ideas", "Zines"]);   // numbered, then A-Z; secret hidden
  assert.equal(navItems(FEED, "ja").find((n) => n.route.kind === "projects").label, "作品");  // text from site.ja.md
});

test("interface text: site file over the defaults", () => {
  assert.equal(strings(FEED, "ja").projects, "作品");
  assert.equal(strings(FEED, "en").projects, "Projects");
  assert.equal(strings(null, "en").projects, "Projects");
});
