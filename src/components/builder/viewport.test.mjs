import assert from "node:assert/strict";
import { test } from "node:test";
import { MAX_Z, MIN_Z, centerOn, clampZoom, fitView, isVisible, minimapTransform, screenToWorld, topView, visibleRect, worldToScreen, zoomAt } from "./viewport.js";

const near = (a, b) => assert.ok(Math.abs(a - b) < 1e-9, `${a} !~ ${b}`);

test("screen and world coordinates round-trip", () => {
  const vp = { x: 30, y: -20, z: 1.5 };
  const w = screenToWorld(vp, 130, 55);
  const s = worldToScreen(vp, w.x, w.y);
  near(s.x, 130); near(s.y, 55);
});

test("zooming keeps the point under the cursor fixed and clamps", () => {
  const vp = { x: 10, y: 10, z: 1 };
  const before = screenToWorld(vp, 200, 150);
  const next = zoomAt(vp, 1.6, 200, 150);
  const after = screenToWorld(next, 200, 150);
  near(after.x, before.x); near(after.y, before.y);
  assert.equal(zoomAt(vp, 99, 0, 0).z, MAX_Z);
  assert.equal(clampZoom(0.01), MIN_Z);
});

test("fitView centres bounds and never zooms past maxZ", () => {
  const b = { minX: -150, minY: 0, maxX: 150, maxY: 400 };
  const v = fitView(b, { w: 800, h: 600 });
  assert.equal(v.z, 1);
  near(worldToScreen(v, 0, 200).x, 400); near(worldToScreen(v, 0, 200).y, 300);
  assert.ok(fitView(b, { w: 800, h: 200 }).z < 1);
});

test("topView starts at the top and centred horizontally", () => {
  const b = { minX: -150, minY: 0, maxX: 150, maxY: 2000 };
  const v = topView(b, { w: 600, h: 500 });
  near(worldToScreen(v, 0, 0).x, 300);
  near(worldToScreen(v, 0, 0).y, 32);
  assert.ok(v.z >= 0.7 - 1e-9);
});

test("centerOn, visibleRect and isVisible agree", () => {
  const size = { w: 400, h: 300 };
  const vp = centerOn({ x: 0, y: 0, z: 2 }, size, 50, 80);
  const c = worldToScreen(vp, 50, 80);
  near(c.x, 200); near(c.y, 150);
  const r = visibleRect(vp, size);
  near(r.w, 200); near(r.h, 150);
  assert.ok(isVisible(vp, size, { x: 40, y: 70, w: 20, h: 20 }));
  assert.equal(isVisible(vp, size, { x: 500, y: 70, w: 20, h: 20 }), false);
});

test("the minimap transform contains both bounds and viewport", () => {
  const b = { minX: -150, minY: 0, maxX: 150, maxY: 600 };
  const t = minimapTransform(b, { x: -200, y: 100, w: 400, h: 300 }, { w: 120, h: 160 });
  assert.ok(t.s > 0);
  for (const [x, y] of [[-200, 0], [200, 600]]) {
    const sx = x * t.s + t.ox, sy = y * t.s + t.oy;
    assert.ok(sx >= 0 && sx <= 120 && sy >= 0 && sy <= 160);
  }
});

import { startView } from "./viewport.js";

test("startView centres the spine, fits the width and shrinks (but not below minZ) to show a short flow", () => {
  const wide = startView({ w: 1000, h: 800 }, 600);
  assert.equal(wide.z, 1);
  assert.equal(wide.x, 500);
  assert.ok(startView({ w: 1000, h: 500 }, 900).z >= 0.75 - 1e-9);
  assert.ok(startView({ w: 1000, h: 500 }, 900).z < 1);
  const phone = startView({ w: 390, h: 600 }, 2000);
  assert.ok(phone.z <= (390 - 32) / 300 + 1e-9);
  assert.equal(phone.y, 64);
  assert.ok(startView({ w: 700, h: 800 }, 600).z < 1, "branch pills must stay inside a narrow canvas");
});
