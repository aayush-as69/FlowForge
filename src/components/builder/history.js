// Undo/redo stack. Rapid edits with the same `key` (typing in one field) coalesce into one undo step.
export const LIMIT = 100;
const WINDOW_MS = 900;

export const createHistory = (present) => ({ past: [], present, future: [], key: null, at: 0 });

export function push(h, next, { key = null, now = Date.now() } = {}) {
  if (next === h.present) return h;
  if (key && h.key === key && now - h.at < WINDOW_MS && h.past.length) {
    return { ...h, present: next, future: [], at: now };
  }
  return { past: [...h.past, h.present].slice(-LIMIT), present: next, future: [], key, at: now };
}

export const canUndo = (h) => h.past.length > 0;
export const canRedo = (h) => h.future.length > 0;

export function undo(h) {
  if (!canUndo(h)) return h;
  const past = h.past.slice(0, -1);
  return { past, present: h.past[h.past.length - 1], future: [h.present, ...h.future], key: null, at: 0 };
}

export function redo(h) {
  if (!canRedo(h)) return h;
  return { past: [...h.past, h.present], present: h.future[0], future: h.future.slice(1), key: null, at: 0 };
}
