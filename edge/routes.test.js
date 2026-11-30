// node --test edge/routes.test.js   (routes are shared by the app and the worker)
import assert from "node:assert/strict";
import { test } from "node:test";
import { parse, pathFor, resolve, siteName } from "../public/assets/routes.js";

test("parse", () => {
  assert.deepEqual(parse("/"), { lang: "en", kind: "page", id: "index" });
  assert.deepEqual(parse("/ja/"), { lang: "ja", kind: "page", id: "index" });
  assert.deepEqual(parse("/about/"), { lang: "en", kind: "page", id: "about" });
  assert.deepEqual(parse("/ja/projects/"), { lang: "ja", kind: "projects", id: null });
  assert.deepEqual(parse("/projects/lan-tabletop/"), { lang: "en", kind: "project", id: "lan-tabletop" });
  assert.deepEqual(parse("/about"), { redirect: "/about/" });
  assert.deepEqual(parse("/en/projects/"), { redirect: "/projects/" });
  for (const bad of ["/index/", "/a/b/", "/projects/x/y/", "/Caps/", "/../", "/ja/ja/x/"]) assert.equal(parse(bad), null, bad);
});

test("pathFor round-trips", () => {
  for (const [lang, kind, id] of [["en", "page", "index"], ["ja", "page", "about"], ["ja", "projects", null], ["en", "project", "x"]]) {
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
