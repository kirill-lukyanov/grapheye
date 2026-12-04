// Client-side import: read a graph file as text and replace the server graph
// (mirror of exportGraph in exportclient.js).
import { request } from "./api.js";
import { toast } from "./ui.js";

const ACCEPTED = [".graphml", ".gexf", ".gml", ".json"];

export function importGraphFile(file) {
  const name = (file && file.name) || "";
  if (!ACCEPTED.some((ext) => name.toLowerCase().endsWith(ext))) {
    toast(`Import: unsupported format (expected ${ACCEPTED.join(", ")})`);
    return;
  }
  const reader = new FileReader();
  reader.onerror = () => toast("Import failed: cannot read file");
  reader.onload = () => {
    const body = { filename: name, content: String(reader.result || "") };
    const done = (payload) => {
      const stats = (payload && payload.stats) || {};
      toast(`Import: ${stats.nodes || 0} nodes, ${stats.edges || 0} edges`);
    };
    request("POST", "/api/graph/import", body)
      .then(done)
      .catch((e) => {
        if (
          /does not match/.test(String((e && e.message) || "")) &&
          window.confirm(
            "Imported graph type (directed/multigraph) does not match the current graph. Convert it automatically? Parallel edges may merge and directions may be lost."
          )
        ) {
          request("POST", "/api/graph/import", { ...body, convert: true })
            .then(done)
            .catch((err) => console.error("import failed:", err));
        } else {
          console.error("import failed:", e);
        }
      });
  };
  reader.readAsText(file);
}
