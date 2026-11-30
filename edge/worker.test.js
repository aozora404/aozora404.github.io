// node --test edge/worker.test.js   (the worker's own behaviour, without home or Cloudflare)
import assert from "node:assert/strict";
import { test } from "node:test";
import worker from "./worker.js";

test("www redirects to the one address, keeping path and query", async () => {
  const env = { CANONICAL_HOST: "amemiya-h.com" };
  const res = await worker.fetch(new Request("https://www.amemiya-h.com/ja/projects/?x=1"), env);
  assert.equal(res.status, 301);
  assert.equal(res.headers.get("location"), "https://amemiya-h.com/ja/projects/?x=1");
});

test("the address itself and local dev are not redirected", async () => {
  for (const url of ["https://amemiya-h.com/robots.txt", "http://localhost:8787/robots.txt"]) {
    const res = await worker.fetch(new Request(url), { CANONICAL_HOST: "amemiya-h.com" });
    assert.equal(res.status, 200, url);
  }
});

test("security headers on every response; HSTS only on the real address", async () => {
  const env = { CANONICAL_HOST: "amemiya-h.com" };
  for (const url of ["https://amemiya-h.com/robots.txt", "https://www.amemiya-h.com/x", "https://amemiya-h.com/wp-login.php"]) {
    const res = await worker.fetch(new Request(url), env);
    assert.match(res.headers.get("content-security-policy"), /script-src 'self'/, url);
    assert.equal(res.headers.get("x-frame-options"), "DENY", url);
  }
  const real = await worker.fetch(new Request("https://amemiya-h.com/robots.txt"), env);
  assert.match(real.headers.get("strict-transport-security"), /max-age=15552000/);
  const dev = await worker.fetch(new Request("http://localhost:8787/robots.txt"), env);
  assert.equal(dev.headers.get("strict-transport-security"), null);
});
