"use client";
import { useCallback, useSyncExternalStore } from "react";

import { THEME_KEY } from "@/lib/theme-script";

// The preference is "light", "dark" or "system". Only an explicit choice is stored; "system" removes the key, so
// the page follows the operating system again.
const PREFS = ["light", "dark", "system"];

export function readPreference() {
  try {
    const t = localStorage.getItem(THEME_KEY);
    return t === "light" || t === "dark" ? t : "system";
  } catch {
    return "system";
  }
}

export function resolveTheme(pref, systemDark) {
  return pref === "system" ? (systemDark ? "dark" : "light") : pref;
}

const listeners = new Set();
const darkQuery = () => (typeof window !== "undefined" && window.matchMedia ? window.matchMedia("(prefers-color-scheme: dark)") : null);

function apply(pref) {
  document.documentElement.dataset.theme = resolveTheme(pref, !!darkQuery()?.matches);
}

export function setPreference(pref) {
  if (!PREFS.includes(pref)) return;
  try {
    if (pref === "system") localStorage.removeItem(THEME_KEY);
    else localStorage.setItem(THEME_KEY, pref);
  } catch { /* private mode: the choice lasts for this page only */ }
  apply(pref);
  listeners.forEach((l) => l());
}

function subscribe(listener) {
  listeners.add(listener);
  const mq = darkQuery();
  const onSystem = () => { if (readPreference() === "system") apply("system"); listener(); };
  // Another tab changed the preference.
  const onStorage = (e) => { if (e.key === THEME_KEY || e.key === null) { apply(readPreference()); listener(); } };
  mq?.addEventListener?.("change", onSystem);
  window.addEventListener("storage", onStorage);
  return () => { listeners.delete(listener); mq?.removeEventListener?.("change", onSystem); window.removeEventListener("storage", onStorage); };
}

/** { preference, theme, setPreference }. On the server (and the first client render) the preference reads as "system". */
export function useTheme() {
  const preference = useSyncExternalStore(subscribe, readPreference, () => "system");
  const theme = useSyncExternalStore(subscribe, () => document.documentElement.dataset.theme || "light", () => "light");
  return { preference, theme, setPreference: useCallback((p) => setPreference(p), []) };
}
