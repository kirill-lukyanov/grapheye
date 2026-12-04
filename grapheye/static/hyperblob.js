// Organic hyperedge blobs (metaballs over members plus skeleton).
//
// An implicit surface (metaballs) over the members plus a skeleton of
// minimum spanning tree edges (as in Bubble Sets): the blob is always connected,
// with no corners by design. The contour is extracted with marching squares and smoothed
// with a Chaikin filter. No special cases needed: 1 node — circle, 2 — capsule,
// a cluster — a single blob, scattered members — a "sausage" along the skeleton.
//
// Works in any ctx coordinate system (world coordinates — main canvas,
// screen ones — overlay): pts and R are given in ctx units.

function primMST(pts) {
  const n = pts.length;
  if (n < 2) return [];
  const used = new Array(n).fill(false);
  const best = new Array(n).fill(Infinity);
  const parent = new Array(n).fill(-1);
  const d2 = (a, b) => {
    const dx = a.x - b.x;
    const dy = a.y - b.y;
    return dx * dx + dy * dy;
  };
  used[0] = true;
  for (let j = 1; j < n; j++) {
    best[j] = d2(pts[0], pts[j]);
    parent[j] = 0;
  }
  const edges = [];
  for (let k = 1; k < n; k++) {
    let v = -1;
    let bd = Infinity;
    for (let j = 0; j < n; j++) {
      if (!used[j] && best[j] < bd) {
        bd = best[j];
        v = j;
      }
    }
    if (v < 0) break;
    used[v] = true;
    edges.push([parent[v], v]);
    for (let j = 0; j < n; j++) {
      if (used[j]) continue;
      const d = d2(pts[v], pts[j]);
      if (d < best[j]) {
        best[j] = d;
        parent[j] = v;
      }
    }
  }
  return edges;
}

// Field sources: members (weight 1) + skeleton points along MST edges (weight 0.75).
function buildSources(pts, R) {
  const src = pts.map((p) => ({ x: p.x, y: p.y, w: 1 }));
  if (pts.length > 1 && R > 0) {
    const step = Math.max(R / 2, 1e-6);
    for (const [i, j] of primMST(pts)) {
      const a = pts[i];
      const b = pts[j];
      const d = Math.hypot(b.x - a.x, b.y - a.y);
      if (!(d > 1e-9)) continue;
      const m = Math.floor(d / step);
      for (let k = 1; k <= m; k++) {
        const t = k / (m + 1);
        src.push({ x: a.x + (b.x - a.x) * t, y: a.y + (b.y - a.y) * t, w: 0.75 });
      }
    }
  }
  return src;
}

// Compact smooth kernel: (1-(d/R)^2)^2 inside the radius, 0 outside.
function fieldAt(src, R2, x, y) {
  let f = 0;
  for (let i = 0; i < src.length; i++) {
    const s = src[i];
    const dx = x - s.x;
    const dy = y - s.y;
    const d2 = dx * dx + dy * dy;
    if (d2 >= R2) continue;
    const t = 1 - d2 / R2;
    f += s.w * t * t;
  }
  return f;
}

// Marching squares: contour segments at the given level. Cell corners:
// v0=TL(8), v1=TR(4), v2=BR(2), v3=BL(1); saddles 5/10 — through the center.
function contourSegments(src, R2, x0, y0, nx, ny, cell, level) {
  const W = nx + 1;
  const vals = new Float64Array(W * (ny + 1));
  for (let j = 0; j <= ny; j++) {
    for (let i = 0; i <= nx; i++) {
      vals[j * W + i] = fieldAt(src, R2, x0 + i * cell, y0 + j * cell);
    }
  }
  const segs = [];
  const line = (ax, ay, bx, by) => segs.push([ax, ay, bx, by]);
  for (let j = 0; j < ny; j++) {
    for (let i = 0; i < nx; i++) {
      const v0 = vals[j * W + i];
      const v1 = vals[j * W + i + 1];
      const v2 = vals[(j + 1) * W + i + 1];
      const v3 = vals[(j + 1) * W + i];
      let idx = 0;
      if (v0 > level) idx |= 8;
      if (v1 > level) idx |= 4;
      if (v2 > level) idx |= 2;
      if (v3 > level) idx |= 1;
      if (idx === 0 || idx === 15) continue;
      const x = x0 + i * cell;
      const y = y0 + j * cell;
      const Xi = (a, b, va, vb) => a + ((level - va) / (vb - va)) * (b - a);
      const T = [Xi(x, x + cell, v0, v1), y];
      const Rr = [x + cell, Xi(y, y + cell, v1, v2)];
      const B = [Xi(x, x + cell, v3, v2), y + cell];
      const L = [x, Xi(y, y + cell, v0, v3)];
      switch (idx) {
        case 1:
        case 14:
          line(...L, ...B);
          break;
        case 2:
        case 13:
          line(...B, ...Rr);
          break;
        case 3:
        case 12:
          line(...L, ...Rr);
          break;
        case 4:
        case 11:
          line(...T, ...Rr);
          break;
        case 6:
          line(...T, ...B);
          break;
        case 7:
        case 8:
          line(...T, ...L);
          break;
        case 9:
          line(...T, ...B);
          break;
        case 5: {
          const c = (v0 + v1 + v2 + v3) / 4;
          if (c > level) {
            line(...T, ...Rr);
            line(...L, ...B);
          } else {
            line(...T, ...L);
            line(...Rr, ...B);
          }
          break;
        }
        case 10: {
          const c = (v0 + v1 + v2 + v3) / 4;
          if (c > level) {
            line(...T, ...L);
            line(...B, ...Rr);
          } else {
            line(...T, ...Rr);
            line(...L, ...B);
          }
          break;
        }
      }
    }
  }
  return segs;
}

// Stitch segments into closed (or nearly closed) contours.
function joinSegments(segs) {
  const key = (x, y) => Math.round(x * 1e4) + ":" + Math.round(y * 1e4);
  const at = new Map();
  segs.forEach((s, i) => {
    for (const e of [0, 2]) {
      const kk = key(s[e], s[e + 1]);
      if (!at.has(kk)) at.set(kk, []);
      at.get(kk).push(i);
    }
  });
  const used = new Array(segs.length).fill(false);
  const loops = [];
  for (let i = 0; i < segs.length; i++) {
    if (used[i]) continue;
    used[i] = true;
    const s = segs[i];
    const loop = [
      [s[0], s[1]],
      [s[2], s[3]],
    ];
    const startK = key(loop[0][0], loop[0][1]);
    let curK = key(loop[1][0], loop[1][1]);
    let guard = segs.length + 5;
    while (curK !== startK && guard-- > 0) {
      const cand = (at.get(curK) || []).find((j) => !used[j]);
      if (cand === undefined) break;
      used[cand] = true;
      const cs = segs[cand];
      const p0 = [cs[0], cs[1]];
      const p1 = [cs[2], cs[3]];
      loop.push(key(p0[0], p0[1]) === curK ? p1 : p0);
      const last = loop[loop.length - 1];
      curK = key(last[0], last[1]);
    }
    loops.push(loop);
  }
  return loops;
}

function chaikinClosed(pts) {
  const out = [];
  for (let i = 0; i < pts.length; i++) {
    const p = pts[i];
    const q = pts[(i + 1) % pts.length];
    out.push([p[0] * 0.75 + q[0] * 0.25, p[1] * 0.75 + q[1] * 0.25]);
    out.push([p[0] * 0.25 + q[0] * 0.75, p[1] * 0.25 + q[1] * 0.75]);
  }
  return out;
}

/** Convex hull (Andrew's monotone chain) for the polygon style.
 * Returns hull vertices CCW without repeating the first point. */
export function convexHull(pts) {
  if (pts.length <= 1) return pts.slice();
  const sorted = [...pts].sort((a, b) => (a.x === b.x ? a.y - b.y : a.x - b.x));
  const cross = (o, a, b) => (a.x - o.x) * (b.y - o.y) - (a.y - o.y) * (b.x - o.x);
  const lower = [];
  for (const p of sorted) {
    while (lower.length >= 2 && cross(lower[lower.length - 2], lower[lower.length - 1], p) <= 0) lower.pop();
    lower.push(p);
  }
  const upper = [];
  for (let i = sorted.length - 1; i >= 0; i--) {
    const p = sorted[i];
    while (upper.length >= 2 && cross(upper[upper.length - 2], upper[upper.length - 1], p) <= 0) upper.pop();
    upper.push(p);
  }
  lower.pop();
  upper.pop();
  return lower.concat(upper);
}

/** Build a filled-polygon path through member centers.
 * 1 node — circle of radius pad around the center, 2 — segment between centers,
 * 3+ — convex hull with vertices exactly at node centers.
 * pad is used only for the single-point case (to keep it visible).
 * Works in any ctx coordinate system (world or screen).
 * Returns 'circle', 'segment' or 'poly', or false if there is nothing to draw. */
export function tracePolygon(ctx, pts, pad = 0) {
  const live = pts.filter((p) => p && isFinite(p.x) && isFinite(p.y));
  if (!live.length) return false;
  if (live.length === 1) {
    const r = pad > 0 ? pad : 10;
    ctx.beginPath();
    ctx.arc(live[0].x, live[0].y, r, 0, 2 * Math.PI);
    return "circle";
  }
  if (live.length === 2) {
    const [a, b] = live;
    if (!(Math.hypot(b.x - a.x, b.y - a.y) > 1e-9)) {
      const r = pad > 0 ? pad : 10;
      ctx.beginPath();
      ctx.arc(a.x, a.y, r, 0, 2 * Math.PI);
      return "circle";
    }
    ctx.beginPath();
    ctx.moveTo(a.x, a.y);
    ctx.lineTo(b.x, b.y);
    ctx.closePath();
    return "segment";
  }
  const hull = convexHull(live);
  if (hull.length < 3) {
    return tracePolygon(ctx, hull.length ? hull : live.slice(0, 2), pad);
  }
  ctx.beginPath();
  hull.forEach((p, i) => {
    if (i === 0) ctx.moveTo(p.x, p.y);
    else ctx.lineTo(p.x, p.y);
  });
  ctx.closePath();
  return "poly";
}

/** Build a closed blob path in ctx around pts with influence radius R.
 * Returns false if no contour is found. */
export function traceBlob(ctx, pts, R) {
  const live = pts.filter((p) => p && isFinite(p.x) && isFinite(p.y));
  if (!live.length || !(R > 0)) return false;
  const src = buildSources(live, R);
  const margin = R * 1.25;
  let minX = Infinity;
  let minY = Infinity;
  let maxX = -Infinity;
  let maxY = -Infinity;
  for (const s of src) {
    if (s.x - margin < minX) minX = s.x - margin;
    if (s.y - margin < minY) minY = s.y - margin;
    if (s.x + margin > maxX) maxX = s.x + margin;
    if (s.y + margin > maxY) maxY = s.y + margin;
  }
  let cell = Math.min(14, Math.max(3, R / 3.5));
  let nx = Math.max(1, Math.ceil((maxX - minX) / cell));
  let ny = Math.max(1, Math.ceil((maxY - minY) / cell));
  if (nx * ny > 24000) {
    const k = Math.sqrt((nx * ny) / 24000);
    cell *= k;
    nx = Math.max(1, Math.ceil((maxX - minX) / cell));
    ny = Math.max(1, Math.ceil((maxY - minY) / cell));
  }
  if (nx < 2 || ny < 2) {
    // Tiny blob — just a circle.
    ctx.beginPath();
    ctx.arc(live[0].x, live[0].y, R * 0.85, 0, 2 * Math.PI);
    return true;
  }
  const segs = contourSegments(src, R * R, minX, minY, nx, ny, cell, 0.5);
  if (!segs.length) return false;
  const loops = joinSegments(segs).filter((l) => l.length >= 4);
  if (!loops.length) return false;
  ctx.beginPath();
  for (const loop of loops) {
    const sm = chaikinClosed(chaikinClosed(loop));
    ctx.moveTo(sm[0][0], sm[0][1]);
    for (let i = 1; i < sm.length; i++) ctx.lineTo(sm[i][0], sm[i][1]);
    ctx.closePath();
  }
  return true;
}
