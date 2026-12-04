// Client-side export: JSON/CSV/GraphML/GEXF/GML are downloaded from the server,
// PNG is captured from the active canvas (2D or 3D).
import { state } from "./state.js";
import { toast } from "./ui.js";
import { get3d } from "./graph3d.js";
import { bgColors } from "./theme.js";

const FILENAMES = {
  graphml: "graph.graphml",
  gexf: "graph.gexf",
  gml: "graph.gml",
  json: "graph.json",
  csv: "graph-csv.zip",
};

function triggerDownload(blob, filename) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1500);
}

async function download(path, filename) {
  const res = await fetch(path, { cache: "no-store" });
  if (!res.ok) {
    let detail = res.statusText || "request failed";
    try {
      const payload = await res.json();
      if (payload && payload.detail) detail = payload.detail;
    } catch {}
    throw new Error(detail);
  }
  triggerDownload(await res.blob(), filename);
}

function paint2dBackground(width, height) {
  const canvas = document.createElement("canvas");
  canvas.width = width;
  canvas.height = height;
  const ctx = canvas.getContext("2d");
  const { mode, gradient, a, b } = bgColors();
  if (mode === "solid") {
    ctx.fillStyle = a;
  } else {
    const fill =
      gradient === "linear"
        ? ctx.createLinearGradient(0, 0, 0, height)
        : ctx.createRadialGradient(
            width / 2,
            height * 0.42,
            Math.max(8, Math.min(width, height) * 0.05),
            width / 2,
            height / 2,
            Math.max(width, height) * 0.75
          );
    fill.addColorStop(0, a);
    fill.addColorStop(1, b);
    ctx.fillStyle = fill;
  }
  ctx.fillRect(0, 0, width, height);
  return canvas;
}

function exportPng() {
  const host = state.mode3d ? document.getElementById("graph3d") : document.getElementById("graph2d");
  // In 2D the first canvas is the group blob overlay — take the main canvas.
  const canvas = host && [...host.querySelectorAll("canvas")].find((c) => !c.classList.contains("hyper-overlay"));
  if (!canvas) {
    toast("No active view for PNG");
    return;
  }
  let out = canvas;
  if (state.mode3d) {
    // preserveDrawingBuffer is enabled in init3d; refresh the frame before capture.
    const graph = get3d();
    try {
      graph.renderer().render(graph.scene(), graph.camera());
    } catch {}
  } else {
    // The 2D canvas is transparent: the background is drawn by the container's CSS.
    const composed = paint2dBackground(canvas.width, canvas.height);
    composed.getContext("2d").drawImage(canvas, 0, 0);
    out = composed;
  }
  out.toBlob((blob) => {
    if (!blob) {
      toast("Failed to capture PNG");
      return;
    }
    triggerDownload(blob, `graph-${state.mode3d ? "3d" : "2d"}.png`);
    toast("Export: PNG");
  }, "image/png");
}

export function exportGraph(fmt) {
  if (fmt === "png") {
    exportPng();
    return;
  }
  const filename = FILENAMES[fmt] || `graph.${fmt}`;
  download(`/api/graph/export?format=${encodeURIComponent(fmt)}`, filename)
    .then(() => toast(`Export: ${filename}`))
    .catch((e) => {
      console.error("export failed:", e);
      toast(`Export failed: ${e.message || "error"}`);
    });
}
