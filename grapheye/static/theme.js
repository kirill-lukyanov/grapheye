import { state } from "./state.js";

export const THEMES = {
  dark: { bg: "#0a0c11", label: "#ffffff", labelSel: "#ffd98a", link: "rgba(150, 165, 200, 0.5)" },
  light: { bg: "#f5f7fa", label: "#1b2233", labelSel: "#d06000", link: "rgba(70, 90, 150, 0.35)" },
};

/** Default background colors for each theme. */
export const THEME_BG = {
  dark: { a: "#1b2133", b: "#0e1016" },
  light: { a: "#ffffff", b: "#f5f7fa" },
};

/** Default contrasting label outline. */
export const THEME_LABEL_OUTLINE = { dark: "#000000", light: "#ffffff" };

export const THEME_CSS = {
  dark: {
    "--bg": "#0a0c11",
    "--bg2": "#151925",
    "--surface-1": "#11141b",
    "--surface-2": "#191d27",
    "--elevated": "#1b1f2a",
    "--sunken": "rgba(0, 0, 0, 0.18)",
    "--panel": "rgba(17, 20, 27, 0.86)",
    "--panel-solid": "#14171f",
    "--border": "rgba(255, 255, 255, 0.075)",
    "--border-strong": "rgba(255, 255, 255, 0.14)",
    "--text": "#e6eaf2",
    "--muted": "#98a1b3",
    "--faint": "#6d7689",
    "--accent": "#7aa2f7",
    "--accent-strong": "#5b82e8",
    "--accent-soft": "rgba(122, 162, 247, 0.14)",
    "--accent-border": "rgba(122, 162, 247, 0.36)",
    "--accent-ring": "rgba(122, 162, 247, 0.4)",
    "--danger": "#f7768e",
    "--danger-soft": "rgba(247, 118, 142, 0.12)",
    "--ok": "#5eead4",
    "--warn": "#fbbf24",
    "--btn-bg": "rgba(255, 255, 255, 0.045)",
    "--btn-hover": "rgba(255, 255, 255, 0.075)",
    "--btn-active": "rgba(255, 255, 255, 0.11)",
    "--input-bg": "rgba(255, 255, 255, 0.045)",
    "--input-hover": "rgba(255, 255, 255, 0.07)",
    "--modal-dim": "rgba(4, 6, 10, 0.62)",
    "--shadow-1": "0 1px 2px rgba(0, 0, 0, 0.28)",
    "--shadow-2": "0 8px 24px rgba(0, 0, 0, 0.36)",
    "--shadow-3": "0 20px 60px rgba(0, 0, 0, 0.55)",
    "--shadow-side": "-18px 0 48px rgba(0, 0, 0, 0.4)",
  },
  light: {
    "--bg": "#f5f7fa",
    "--bg2": "#ffffff",
    "--surface-1": "#f7f8fb",
    "--surface-2": "#eef1f7",
    "--elevated": "#ffffff",
    "--sunken": "rgba(24, 38, 70, 0.05)",
    "--panel": "rgba(255, 255, 255, 0.86)",
    "--panel-solid": "#ffffff",
    "--border": "rgba(24, 38, 70, 0.10)",
    "--border-strong": "rgba(24, 38, 70, 0.18)",
    "--text": "#1b2233",
    "--muted": "#5f6b81",
    "--faint": "#8791a5",
    "--accent": "#3f6fe0",
    "--accent-strong": "#2f5ecb",
    "--accent-soft": "rgba(63, 111, 224, 0.10)",
    "--accent-border": "rgba(63, 111, 224, 0.32)",
    "--accent-ring": "rgba(63, 111, 224, 0.28)",
    "--danger": "#d93a4a",
    "--danger-soft": "rgba(217, 58, 74, 0.10)",
    "--ok": "#0f9f8a",
    "--warn": "#b7791f",
    "--btn-bg": "rgba(24, 38, 70, 0.045)",
    "--btn-hover": "rgba(24, 38, 70, 0.08)",
    "--btn-active": "rgba(24, 38, 70, 0.12)",
    "--input-bg": "rgba(24, 38, 70, 0.04)",
    "--input-hover": "rgba(24, 38, 70, 0.06)",
    "--modal-dim": "rgba(18, 28, 45, 0.42)",
    "--shadow-1": "0 1px 2px rgba(24, 38, 70, 0.10)",
    "--shadow-2": "0 8px 24px rgba(24, 38, 70, 0.12)",
    "--shadow-3": "0 20px 60px rgba(24, 38, 70, 0.14)",
    "--shadow-side": "-18px 0 48px rgba(24, 38, 70, 0.10)",
  },
};

export const themeLink = () => (THEMES[state.settings.theme] || THEMES.dark).link;

const LABEL_KEYS = {
  node: { color: "nodeLabelColor", outlineSize: "nodeLabelOutlineSize", outlineColor: "nodeLabelOutlineColor", defaultOutline: 1 },
  edge: { color: "edgeLabelColor", outlineSize: "edgeLabelOutlineSize", outlineColor: "edgeLabelOutlineColor", defaultOutline: 1 },
  weight: { color: "weightLabelColor", outlineSize: "weightLabelOutlineSize", outlineColor: "weightLabelOutlineColor", defaultOutline: 1 },
};

/** Label text color: an empty setting means the current theme's color. */
export function labelColor(kind) {
  const s = state.settings;
  const theme = THEMES[s.theme] || THEMES.dark;
  const key = (LABEL_KEYS[kind] || LABEL_KEYS.node).color;
  return s[key] || theme.label;
}

/** Label outline color: an empty setting means the current theme's color. */
export function labelOutlineColor(kind) {
  const s = state.settings;
  const key = (LABEL_KEYS[kind] || LABEL_KEYS.node).outlineColor;
  return s[key] || (THEME_LABEL_OUTLINE[s.theme] || THEME_LABEL_OUTLINE.dark);
}

export function labelOutlineSize(kind) {
  const s = state.settings;
  const cfg = LABEL_KEYS[kind] || LABEL_KEYS.node;
  const value = Number(s[cfg.outlineSize]);
  return Number.isFinite(value) && value >= 0 ? value : cfg.defaultOutline;
}

let _bgTex = null;

function isThemeBg(a, b) {
  const x = String(a || "").toLowerCase();
  const y = String(b || "").toLowerCase();
  return Object.values(THEME_BG).some((pair) => pair.a === x && pair.b === y);
}

/** Background colors: empty values or the default pair of any theme mean
 * "use the current theme's default". This keeps the reset button and theme
 * switching consistent, and stale saved dark defaults don't interfere with the light theme. */
export function bgColors() {
  const s = state.settings;
  const fallback = THEME_BG[s.theme] || THEME_BG.dark;
  const auto = isThemeBg(s.bgColor1, s.bgColor2);
  return {
    mode: s.bgMode === "solid" ? "solid" : "gradient",
    gradient: s.bgGradient === "linear" ? "linear" : "radial",
    a: auto ? fallback.a : s.bgColor1 || fallback.a,
    b: auto ? fallback.b : s.bgColor2 || fallback.b,
  };
}

function makeBgTexture() {
  const { mode, gradient, a, b } = bgColors();
  const c = document.createElement("canvas");
  c.width = c.height = 256;
  const ctx = c.getContext("2d");
  let fill = a;
  if (mode === "gradient") {
    fill =
      gradient === "linear"
        ? ctx.createLinearGradient(0, 0, 0, 256)
        : ctx.createRadialGradient(128, 112, 16, 128, 128, 190);
    fill.addColorStop(0, a);
    fill.addColorStop(1, b);
  }
  ctx.fillStyle = fill;
  ctx.fillRect(0, 0, 256, 256);
  const tex = new THREE.CanvasTexture(c);
  tex.colorSpace = THREE.SRGBColorSpace;
  return tex;
}

/** Apply the background to 2D (CSS) and 3D (scene.background). */
export function applyBackground(graph3) {
  const { mode, gradient, a, b } = bgColors();
  const el = document.getElementById("graph2d");
  if (el) {
    el.style.background =
      mode === "solid"
        ? a
        : gradient === "linear"
          ? `linear-gradient(to bottom, ${a}, ${b})`
          : `radial-gradient(ellipse at 50% 42%, ${a}, ${b})`;
  }
  if (!graph3) return;
  if (_bgTex) _bgTex.dispose();
  _bgTex = makeBgTexture();
  graph3.scene().background = _bgTex;
}

export function applyTheme(graph3) {
  const theme = state.settings.theme === "light" ? "light" : "dark";
  document.documentElement.dataset.theme = theme;
  const css = THEME_CSS[theme];
  const rs = document.documentElement.style;
  rs.colorScheme = state.settings.theme === "light" ? "light" : "dark";
  for (const [k, v] of Object.entries(css)) rs.setProperty(k, v);
  applyBackground(graph3);
}
