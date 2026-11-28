export function getInitialTheme() {
  try {
    const saved =
      window.localStorage.getItem("labellens.theme") ||
      window.localStorage.getItem("nutriai.theme") ||
      "dark";
    if (saved === "light") return "light";
    if (saved === "system") {
      return window.matchMedia("(prefers-color-scheme: light)").matches ? "light" : "dark";
    }
    return "dark";
  } catch {
    return "dark";
  }
}

export function applyThemePreference(theme) {
  const resolved = theme === "light" ? "light" : "dark";
  document.documentElement.dataset.theme = resolved;
  const meta = document.querySelector('meta[name="theme-color"]');
  if (meta) {
    meta.setAttribute("content", resolved === "light" ? "#f5f8f5" : "#07100c");
  }
  try {
    window.localStorage.setItem("labellens.theme", resolved);
  } catch {
    // ignore storage errors in private browsing
  }
  return resolved;
}
