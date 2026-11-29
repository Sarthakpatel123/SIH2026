import { useCallback, useEffect, useState } from "react";

const KEY = "rail-twin-theme";
const THEME_COLOR = { light: "#F8FAF9", dark: "#172024" }; // top-bar colour, for the browser chrome

function storedChoice() {
  try {
    const t = localStorage.getItem(KEY);
    return t === "light" || t === "dark" ? t : null;
  } catch {
    return null;
  }
}

function systemTheme() {
  return window.matchMedia?.("(prefers-color-scheme: dark)").matches ? "dark" : "light";
}

/**
 * Light / dark theme. Follows the operating system until the user picks one
 * with the toggle; that choice is remembered on this browser.
 */
export function useTheme() {
  const [choice, setChoice] = useState(storedChoice);
  const [system, setSystem] = useState(systemTheme);
  const theme = choice || system;

  useEffect(() => {
    const media = window.matchMedia?.("(prefers-color-scheme: dark)");
    if (!media) return undefined;
    const onChange = (e) => setSystem(e.matches ? "dark" : "light");
    media.addEventListener("change", onChange);
    return () => media.removeEventListener("change", onChange);
  }, []);

  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    document.querySelector('meta[name="theme-color"]')?.setAttribute("content", THEME_COLOR[theme]);
  }, [theme]);

  const choose = useCallback((next) => {
    if (next !== "light" && next !== "dark") return;
    setChoice(next);
    try { localStorage.setItem(KEY, next); } catch { /* private mode: still switches for this visit */ }
  }, []);

  return { theme, choose };
}
