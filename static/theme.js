// Loaded in each page's <head>, so a dark page never flashes white first.
function prefersDark() {
  try {
    const saved = localStorage.getItem("setting.darkMode");
    if (saved !== null) return saved === "1";
  } catch {}
  return matchMedia("(prefers-color-scheme: dark)").matches;
}

function applyTheme() {
  document.documentElement.dataset.theme = prefersDark() ? "dark" : "light";
}

applyTheme();
