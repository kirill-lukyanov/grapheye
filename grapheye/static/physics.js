/* global d3 */
import { state, LINK_CURVE_2D, LINK_CURVE_3D } from "./state.js";
import { nid } from "./utils.js";
import { get3d, refreshLinkCurves3d } from "./graph3d.js";
import { get2d, refresh2dShadow } from "./graph2d.js";
import { linkCurveK } from "./viewcommon.js";

const ALPHA_DECAY = 0.0228;
const CONTINUOUS_ALPHA_DECAY = 0.05;
const COOLDOWN_MS = 1200;
// Engine stop threshold. Without it (d3AlphaMin = 0) "continuous physics"
// runs collide forever: alpha is nearly zero, but the collision force doesn't
// depend on alpha and keeps nudging nodes — the graph never comes to rest.
const ALPHA_MIN = 0.002;

/** Gap around a node beyond its visual radius __r for the collision force. */
export const COLLIDE_PAD = 3;
export const COLLIDE_STRENGTH = 0.8;

// Repulsion range in link distance units. d3 forceManyBody is infinite by
// default, and an isolated node (no forceLink pulling it toward its neighbors)
// is repelled from the graph indefinitely — flying off screen.
// We limit interaction to a local area: beyond distanceMax the charge
// contribution is zero, and such a node just hangs near the graph.
const CHARGE_DISTANCE_FACTOR = 2;

/** Maximum distance at which repulsion still applies. */
const chargeDistanceMax = () => (Number(state.settings.linkDistance) || 65) * CHARGE_DISTANCE_FACTOR;

export const collideRadius = (n) => {
  const r = n && isFinite(n.__r) ? n.__r : 3.5;
  return (r > 0 ? r : 3.5) + COLLIDE_PAD;
};

/** Create a collision force matching the visual node size (__r).
 * d3 is loaded from the local vendor copy (static/vendor/d3/). */
export function initCollide() {
  if (typeof d3 === "undefined" || !d3.forceCollide) {
    console.warn("d3-force unavailable — node collisions disabled");
    return;
  }
  const on = state.settings.physics;
  get3d().d3Force("collide", d3.forceCollide(collideRadius).strength(on ? COLLIDE_STRENGTH : 0));
  get2d().d3Force("collide", d3.forceCollide(collideRadius).strength(on ? COLLIDE_STRENGTH : 0));
}

/** Update collision radii to the current __r (the d3 setter recalculates
 * the cache itself; no simulation restart needed). */
export function refreshCollide() {
  setForce("collide", (f) => {
    if (f.radius) f.radius(collideRadius);
  });
}

export function setForce(name, fn) {
  const f3 = get3d().d3Force(name);
  if (f3) fn(f3);
  const f2 = get2d().d3Force(name);
  if (f2) fn(f2);
}

export const linkStrength3 = (l) => 1 / Math.min(state.linkCounts3.get(nid(l.source)) || 1, state.linkCounts3.get(nid(l.target)) || 1);
export const linkStrength2 = (l) => 1 / Math.min(state.linkCounts2.get(nid(l.source)) || 1, state.linkCounts2.get(nid(l.target)) || 1);

export function setPhysicsForces(on) {
  // An explicit physics/settings change exits the "soft" mode after edits.
  get3d().d3VelocityDecay(0.4);
  get2d().d3VelocityDecay(0.4);
  // UI: 0..100 (higher — stronger repulsion). d3 charge is negative.
  const charge = -Math.max(0, Math.min(100, Number(state.settings.charge) || 0)) * 2;
  setForce("charge", (f) => {
    f.strength(on ? charge : 0);
    // Local area of effect: otherwise isolated nodes fly away.
    if (f.distanceMax) f.distanceMax(chargeDistanceMax());
  });
  setForce("center", (f) => f.strength(on ? state.settings.gravity : 0));
  setForce("link", (f) => {
    f.distance(state.settings.linkDistance);
    f.strength(on ? (f === get3d().d3Force("link") ? linkStrength3 : linkStrength2) : 0);
  });
  setForce("collide", (f) => {
    if (f.radius) f.radius(collideRadius);
    if (f.strength) f.strength(on ? COLLIDE_STRENGTH : 0);
  });
}

export function killSim() {
  get3d().d3AlphaDecay(1);
  get2d().d3AlphaDecay(1);
  for (const view of [state.view3d, state.view2d]) {
    for (const n of view.nodes) {
      n.vx = 0;
      n.vy = 0;
      n.vz = 0;
    }
  }
  setTimeout(() => {
    get3d().d3AlphaDecay(ALPHA_DECAY);
    get2d().d3AlphaDecay(ALPHA_DECAY);
  }, 80);
}

/** Soften a structural edit: graphData() always sets alpha = 1, which makes
 * every node jump. Instead of a hard stop, we heavily damp velocities
 * and temporarily disable forceCenter (it doesn't scale with alpha and would
 * instantly shift the whole graph). Nodes glide to the new equilibrium and then
 * the engine stops via alphaMin. */
const SETTLE_VELOCITY_DECAY = 0.92;

export function softenTransition() {
  if (!state.settings.physics) {
    killSim();
    return;
  }
  get3d().d3VelocityDecay(SETTLE_VELOCITY_DECAY);
  get2d().d3VelocityDecay(SETTLE_VELOCITY_DECAY);
  // center doesn't scale with alpha and at full strength would instantly shift all
  // nodes toward the new centroid. We keep a small fraction: the graph is gently pulled
  // to the center and doesn't drift from the camera after a series of edits.
  setForce("center", (f) => f.strength((Number(state.settings.gravity) || 0) * 0.1));
  for (const view of [state.view3d, state.view2d]) {
    for (const n of view.nodes) {
      n.vx = 0;
      n.vy = 0;
      n.vz = 0;
    }
  }
  // Damping and the weakened center stay until an explicit reheat
  // (drag/"Shake"/settings/layout): restoring them on a timer while
  // alpha hasn't decayed yet would make the graph speed up and jolt again.
}

/** "Continuous physics" mode: the engine must not stop on a timeout.
 * force-graph stops the simulation via cooldownTime, so d3AlphaDecay(0)
 * alone isn't enough. We extend the cooldown: alpha decays as usual
 * (the graph settles), but the engine keeps ticking and responds
 * to edits without "freezing". */
export function applyContinuousPhysics() {
  const on = state.settings.physics && state.settings.continuousPhysics;
  for (const graph of [get3d(), get2d()]) {
    graph.d3AlphaDecay(on ? CONTINUOUS_ALPHA_DECAY : ALPHA_DECAY);
    graph.cooldownTime(on ? Infinity : COOLDOWN_MS);
    // Stop ticks once alpha has decayed anyway: otherwise collide would
    // "jitter" forever even in a visually settled graph.
    graph.d3AlphaMin(ALPHA_MIN);
  }
}

/** Restart the simulation without changing forces. With physics off — just stop. */
export function reheat() {
  if (!state.settings.physics) {
    killSim();
    return;
  }
  get3d().d3VelocityDecay(0.4);
  get2d().d3VelocityDecay(0.4);
  setForce("center", (f) => f.strength(state.settings.gravity));
  applyContinuousPhysics();
  get3d().d3ReheatSimulation();
  get2d().d3ReheatSimulation();
}

let reheatTimer = null;

/** Deferred reheat for sliders: parameters apply immediately (input),
 * while the expensive restart runs once after dragging stops. */
export function scheduleReheat(delay = 250) {
  clearTimeout(reheatTimer);
  clearTimeout(state.shakeTimer);
  reheatTimer = setTimeout(reheat, delay);
}

export function applyPhysics() {
  clearTimeout(state.shakeTimer);
  clearTimeout(reheatTimer);
  setPhysicsForces(state.settings.physics);
  applyContinuousPhysics();
  reheat();
}

export function applyCurve() {
  // An accessor, not a number: in "Only bidirectional" mode some edges
  // stay straight.
  get3d().linkCurvature((l) => linkCurveK(l) * LINK_CURVE_3D);
  get2d().linkCurvature((l) => linkCurveK(l) * LINK_CURVE_2D);
  // 3D edge geometry updates only on simulation ticks — a settled graph
  // has no ticks, so we recompute the curves manually (without reheat).
  refreshLinkCurves3d();
  refresh2dShadow();
}
