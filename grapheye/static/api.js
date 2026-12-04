import { state } from "./state.js";
import { toast } from "./ui.js";

export async function request(method, path, body) {
  if (method !== "GET") state.lastMutationAt = performance.now();
  const res = await fetch(path, {
    method,
    cache: "no-store",
    headers: { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  let payload = null;
  try {
    payload = await res.json();
  } catch {}
  if (!res.ok) {
    const msg = (payload && payload.detail) || res.statusText || "request failed";
    toast(`Error: ${msg}`);
    throw new Error(msg);
  }
  return payload;
}

let eventSource = null;
let reconnectTimer = null;
let reconnectDelay = 1000;
const RECONNECT_MAX = 30000;

function scheduleReconnect(onRevision, onShake) {
  clearTimeout(reconnectTimer);
  reconnectTimer = setTimeout(() => connectEvents(onRevision, onShake), reconnectDelay);
  reconnectDelay = Math.min(reconnectDelay * 2, RECONNECT_MAX);
}

export function connectEvents(onRevision, onShake) {
  if (eventSource) {
    eventSource.close();
    eventSource = null;
  }
  clearTimeout(reconnectTimer);
  const es = new EventSource("/api/graph/events");
  eventSource = es;
  es.onopen = () => {
    if (eventSource !== es) return;
    state.sseConnected = true;
    reconnectDelay = 1000;
  };
  es.addEventListener("revision", (ev) => {
    if (eventSource !== es) return;
    try {
      const r = JSON.parse(ev.data);
      if (r.revision && r.revision !== state.appliedRevision) {
        Promise.resolve(onRevision()).catch((e) => console.error("refresh failed:", e));
      }
    } catch (e) {
      console.error("bad SSE payload:", e);
    }
  });
  es.addEventListener("shake", () => {
    if (eventSource !== es) return;
    if (typeof onShake !== "function") return;
    try {
      onShake();
    } catch (e) {
      console.error("shake failed:", e);
    }
  });
  es.onerror = () => {
    if (eventSource !== es) return;
    state.sseConnected = false;
    es.close();
    eventSource = null;
    scheduleReconnect(onRevision, onShake);
  };
}

export function disconnectEvents() {
  clearTimeout(reconnectTimer);
  reconnectTimer = null;
  if (eventSource) {
    eventSource.close();
    eventSource = null;
  }
  state.sseConnected = false;
}

export async function pollRevision(onRevision) {
  // Background polling — only while SSE isn't connected. Network errors are normal here.
  if (state.sseConnected) return;
  try {
    const res = await fetch("/api/graph/revision", { cache: "no-store" });
    if (!res.ok) return;
    const r = await res.json();
    if (r.revision && r.revision !== state.appliedRevision) await onRevision();
  } catch {}
}
