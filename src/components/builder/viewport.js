// Viewport math for the canvas. A viewport is { x, y, z }: world point (wx, wy) appears at screen (x + wx*z, y + wy*z).
export const MIN_Z = 0.25;
export const MAX_Z = 2;

export const clampZoom = (z) => Math.max(MIN_Z, Math.min(MAX_Z, z));
export const screenToWorld = (vp, sx, sy) => ({ x: (sx - vp.x) / vp.z, y: (sy - vp.y) / vp.z });
export const worldToScreen = (vp, wx, wy) => ({ x: vp.x + wx * vp.z, y: vp.y + wy * vp.z });

/** Change zoom to `nextZ`, keeping the world point under screen (px, py) fixed. */
export function zoomAt(vp, nextZ, px, py) {
  const z = clampZoom(nextZ);
  const w = screenToWorld(vp, px, py);
  return { x: px - w.x * z, y: py - w.y * z, z };
}

/** Viewport that shows `bounds` ({minX,minY,maxX,maxY}) centred in `size` ({w,h}). */
export function fitView(bounds, size, { pad = 40, maxZ = 1 } = {}) {
  const bw = Math.max(1, bounds.maxX - bounds.minX);
  const bh = Math.max(1, bounds.maxY - bounds.minY);
  const z = Math.max(MIN_Z, Math.min(maxZ, (size.w - pad * 2) / bw, (size.h - pad * 2) / bh));
  return { z, x: (size.w - bw * z) / 2 - bounds.minX * z, y: (size.h - bh * z) / 2 - bounds.minY * z };
}

/** Initial view: fit the width, never smaller than `minZ`, and start at the top of the flow. */
export function topView(bounds, size, { pad = 32, minZ = 0.7, maxZ = 1 } = {}) {
  const bw = Math.max(1, bounds.maxX - bounds.minX);
  const fitW = (size.w - pad * 2) / bw;
  const fitAll = fitView(bounds, size, { pad, maxZ });
  const z = Math.max(MIN_Z, Math.min(maxZ, Math.max(fitAll.z, Math.min(minZ, fitW))));
  return { z, x: (size.w - bw * z) / 2 - bounds.minX * z, y: pad - bounds.minY * z };
}

/** Pan so that world point (wx, wy) is at the centre of `size`. */
export const centerOn = (vp, size, wx, wy) => ({ ...vp, x: size.w / 2 - wx * vp.z, y: size.h / 2 - wy * vp.z });

/** The visible world rectangle. */
export function visibleRect(vp, size) {
  return { x: -vp.x / vp.z, y: -vp.y / vp.z, w: size.w / vp.z, h: size.h / vp.z };
}

/** True when the world rect {x,y,w,h} lies fully inside the viewport (with `margin` screen pixels). */
export function isVisible(vp, size, r, margin = 0) {
  const a = worldToScreen(vp, r.x, r.y);
  const b = worldToScreen(vp, r.x + r.w, r.y + r.h);
  return a.x >= margin && a.y >= margin && b.x <= size.w - margin && b.y <= size.h - margin;
}

/** Scale/offset mapping world coordinates into a minimap of `map` ({w,h}) that contains `bounds` and the viewport. */
export function minimapTransform(bounds, view, map, pad = 8) {
  const minX = Math.min(bounds.minX, view.x), minY = Math.min(bounds.minY, view.y);
  const maxX = Math.max(bounds.maxX, view.x + view.w), maxY = Math.max(bounds.maxY, view.y + view.h);
  const s = Math.min((map.w - pad * 2) / Math.max(1, maxX - minX), (map.h - pad * 2) / Math.max(1, maxY - minY));
  return { s, ox: (map.w - (maxX - minX) * s) / 2 - minX * s, oy: (map.h - (maxY - minY) * s) / 2 - minY * s };
}

/**
 * First view of a flow: the spine (world x = 0) centred, the top of the flow at the top, and zoomed so the width
 * (including the failure-branch pills on wide screens) fits. Shrinks down to `minZ` to show the whole flow when it is short.
 */
export function startView(size, flowH, { half = 150, reach = 212, minZ = 0.75 } = {}) {
  const narrow = size.w < 640;
  const zw = Math.min(MAX_Z, 1, narrow ? (size.w - 32) / (half * 2) : (size.w / 2 - 12) / (half + reach));
  const zh = (size.h - 80) / Math.max(1, flowH);
  const z = clampZoom(Math.max(Math.min(zw, zh), Math.min(zw, minZ)));
  return { x: size.w / 2, y: narrow ? 64 : 40, z };
}
