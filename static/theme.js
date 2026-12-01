// Loaded in each page's <head>, so a dark page never flashes white first.
function prefersDark() {
  try {
    const saved = localStorage.getItem("setting.darkMode");
    if (saved !== null) return saved === "1";
  } catch {}
  return matchMedia("(prefers-color-scheme: dark)").matches;
}

// 공 drawn as strokes, so the tab icon does not depend on an installed Korean font.
function faviconHref(box, ink) {
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">
    <rect width="64" height="64" rx="16" fill="${box}"/>
    <g fill="none" stroke="${ink}" stroke-width="5.5" stroke-linecap="round" stroke-linejoin="round">
      <path d="M18 12H46Q46 20 42 26"/><path d="M32 25V34"/><path d="M13 35H51"/><ellipse cx="32" cy="48" rx="13" ry="7.5"/>
    </g></svg>`;
  return `data:image/svg+xml,${encodeURIComponent(svg)}`;
}

function applyTheme() {
  const dark = prefersDark();
  document.documentElement.dataset.theme = dark ? "dark" : "light";
  let icon = document.querySelector('link[rel="icon"]');
  if (!icon) {
    icon = document.createElement("link");
    icon.rel = "icon";
    document.head.append(icon);
  }
  icon.href = dark ? faviconHref("#efb45a", "#1e2027") : faviconHref("#1f5f52", "#ffffff");
}

applyTheme();
