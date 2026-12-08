import test from "node:test";
import assert from "node:assert/strict";
import { readPreference, resolveTheme, setPreference } from "./theme.js";
import { THEME_KEY, THEME_SCRIPT } from "./theme-script.js";

const storage = () => {
  const m = new Map();
  return { getItem: (k) => (m.has(k) ? m.get(k) : null), setItem: (k, v) => m.set(k, String(v)), removeItem: (k) => m.delete(k) };
};

test("system follows the OS; explicit choices win", () => {
  assert.equal(resolveTheme("system", true), "dark");
  assert.equal(resolveTheme("system", false), "light");
  assert.equal(resolveTheme("light", true), "light");
  assert.equal(resolveTheme("dark", false), "dark");
});

test("a choice is stored, applied to <html>, and 'system' clears it", () => {
  globalThis.localStorage = storage();
  window.matchMedia = () => ({ matches: true, addEventListener() {}, removeEventListener() {} });
  setPreference("light");
  assert.equal(localStorage.getItem(THEME_KEY), "light");
  assert.equal(document.documentElement.dataset.theme, "light");
  assert.equal(readPreference(), "light");
  setPreference("system");
  assert.equal(localStorage.getItem(THEME_KEY), null);
  assert.equal(document.documentElement.dataset.theme, "dark");
  setPreference("purple");
  assert.equal(readPreference(), "system");
});

test("the startup script picks the same theme before React loads", () => {
  globalThis.localStorage = storage();
  localStorage.setItem(THEME_KEY, "dark");
  window.matchMedia = () => ({ matches: false });
  globalThis.matchMedia = window.matchMedia;
  new Function("window", "localStorage", "document", THEME_SCRIPT)(window, localStorage, document);
  assert.equal(document.documentElement.dataset.theme, "dark");
  localStorage.removeItem(THEME_KEY);
  new Function("window", "localStorage", "document", THEME_SCRIPT)(window, localStorage, document);
  assert.equal(document.documentElement.dataset.theme, "light");
});
