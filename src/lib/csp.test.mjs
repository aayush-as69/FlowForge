import test from "node:test";
import assert from "node:assert/strict";
import { buildCsp, isProtected, makeNonce } from "./csp.js";

test("buildCsp carries the nonce and no blanket unsafe-inline for scripts", () => {
  const csp = buildCsp("abc123");
  const script = csp.split("; ").find((d) => d.startsWith("script-src"));
  assert.match(script, /'nonce-abc123'/);
  assert.match(script, /'strict-dynamic'/);
  assert.doesNotMatch(script, /unsafe-inline|unsafe-eval/);
  assert.match(csp, /frame-ancestors 'none'/);
  assert.match(csp, /object-src 'none'/);
});

test("buildCsp allows unsafe-eval only in dev", () => {
  assert.match(buildCsp("n", true), /'unsafe-eval'/);
  assert.doesNotMatch(buildCsp("n", false), /'unsafe-eval'/);
});

test("nonces are unique per call", () => {
  assert.notEqual(makeNonce(), makeNonce());
});

test("isProtected matches exact and nested paths only", () => {
  assert.ok(isProtected("/dashboard"));
  assert.ok(isProtected("/builder/12"));
  assert.ok(!isProtected("/login"));
  assert.ok(!isProtected("/dashboards-fake"));
});
