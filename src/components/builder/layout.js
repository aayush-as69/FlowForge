// Canvas layout derived from the ordered step array: one vertical spine, trigger on top, outcome at the bottom.
export const NODE_W = 300;
export const NODE_H = 78;
export const GAP = 60;
export const TRIGGER_H = 60;
export const OUTCOME_H = 64;
export const PILL_W = 156;
export const PILL_H = 30;

/** Cubic connector between two points that leaves/enters vertically (dir "v") or horizontally ("h"). */
export function curve(x1, y1, x2, y2, dir = "v") {
  if (dir === "h") {
    const d = Math.max(24, Math.abs(x2 - x1) / 2);
    return `M${x1},${y1} C${x1 + d},${y1} ${x2 - d},${y2} ${x2},${y2}`;
  }
  const d = Math.max(20, Math.abs(y2 - y1) / 2);
  return `M${x1},${y1} C${x1},${y1 + d} ${x2},${y2 - d} ${x2},${y2}`;
}

export function layoutFlow(steps) {
  const left = -NODE_W / 2;
  const nodes = [{ id: "__trigger", kind: "trigger", x: left, y: 0, w: NODE_W, h: TRIGGER_H }];
  let y = TRIGGER_H + GAP;
  steps.forEach((s, index) => {
    nodes.push({ id: s.id, kind: "step", index, step: s, x: left, y, w: NODE_W, h: NODE_H });
    y += NODE_H + GAP;
  });
  nodes.push({ id: "__outcome", kind: "outcome", x: left, y, w: NODE_W, h: OUTCOME_H });

  const edges = [];
  for (let i = 0; i < nodes.length - 1; i++) {
    const a = nodes[i], b = nodes[i + 1];
    edges.push({ id: `${a.id}>${b.id}`, from: a.id, to: b.id, insertIndex: i, path: curve(0, a.y + a.h, 0, b.y), mid: { x: 0, y: (a.y + a.h + b.y) / 2 } });
  }

  // Failure branch of each policy check: a curved connector off the right edge to a small outcome pill.
  const branches = nodes.filter((n) => n.kind === "step" && n.step.type === "rule").map((n) => {
    const block = n.step.on_fail === "block";
    const px = n.x + n.w + 56, py = n.y + n.h / 2 - 2;
    return { id: `${n.id}:fail`, from: n.id, tone: block ? "red" : "amber", label: block ? "Block for review" : "Flag for approval",
      x: px, y: py, w: PILL_W, h: PILL_H, path: curve(n.x + n.w, n.y + n.h / 2, px, py + PILL_H / 2, "h") };
  });

  const all = [...nodes, ...branches];
  const bounds = {
    minX: Math.min(...all.map((n) => n.x)), minY: 0,
    maxX: Math.max(...all.map((n) => n.x + n.w)), maxY: y + OUTCOME_H,
  };
  return { nodes, edges, branches, bounds };
}

/** Number of step nodes whose centre lies above world y — i.e. the index a new step dropped at y would take. */
export function insertIndexAt(layout, wy) {
  return layout.nodes.filter((n) => n.kind === "step" && n.y + n.h / 2 < wy).length;
}

/**
 * Final index for step `from` dragged so that its centre is at world y: the number of OTHER steps whose centre is above it.
 * `min` keeps nothing above the pinned first step.
 */
export function dropIndexFor(layout, from, centerY, min = 0) {
  const n = layout.nodes.filter((x) => x.kind === "step" && x.index !== from && x.y + x.h / 2 < centerY).length;
  return Math.max(min, n);
}

/** World y of the insertion marker that shows where a dragged step (`from`) will land at final index `to`. */
export function slotY(layout, from, to) {
  const steps = layout.nodes.filter((n) => n.kind === "step");
  if (!steps.length) return layout.nodes[0].y + TRIGGER_H + GAP / 2;
  if (to > from) { const n = steps[Math.min(to, steps.length - 1)]; return n.y + n.h + GAP / 2; }
  const n = steps[Math.max(0, to)];
  return n.y - GAP / 2;
}

/** Marker y for inserting a brand-new step at `index`. */
export function insertSlotY(layout, index) {
  const steps = layout.nodes.filter((n) => n.kind === "step");
  if (index >= steps.length) { const o = layout.nodes[layout.nodes.length - 1]; return o.y - GAP / 2; }
  return steps[index].y - GAP / 2;
}
