// The orb's dots: the ball they lie on, how it turns, and one frame of the logo mark.

export const TAU = Math.PI * 2;
const GOLD = Math.PI * (3 - Math.sqrt(5));
export const NB = 5;
export const clamp = (x, a = 0, b = 1) => Math.max(a, Math.min(b, x));
export const ease = (t) => 1 - Math.pow(1 - t, 3);
export const ease2 = (t) => (t < 0.5 ? 2 * t * t : 1 - Math.pow(-2 * t + 2, 2) / 2);
export const ease3 = (t) => (t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2);
export const frac = (x) => x - Math.floor(x);
export const hex = (h) => [
  parseInt(h.slice(1, 3), 16),
  parseInt(h.slice(3, 5), 16),
  parseInt(h.slice(5, 7), 16),
];
export const mix = (a, b, t) => [
  a[0] + (b[0] - a[0]) * t,
  a[1] + (b[1] - a[1]) * t,
  a[2] + (b[2] - a[2]) * t,
];
export const rgba = (c, a) => `rgba(${c[0] | 0},${c[1] | 0},${c[2] | 0},${a})`;
export const hsh = (i, k = 1) => {
  const x = Math.sin(i * 12.9898 + k * 78.233) * 43758.5453;
  return x - Math.floor(x);
};
export const rotY = (p, a) => {
  const s = Math.sin(a),
    c = Math.cos(a);
  return [p[0] * c + p[2] * s, p[1], -p[0] * s + p[2] * c];
};
export const rotX = (p, a) => {
  const s = Math.sin(a),
    c = Math.cos(a);
  return [p[0], p[1] * c - p[2] * s, p[1] * s + p[2] * c];
};
export const norm = (p) => {
  const l = Math.hypot(p[0], p[1], p[2]) || 1;
  return [p[0] / l, p[1] / l, p[2] / l];
};
export function fib(n) {
  const p = [];
  for (let i = 0; i < n; i++) {
    const y = 1 - (2 * (i + 0.5)) / n,
      r = Math.sqrt(1 - y * y),
      a = i * GOLD;
    p.push([r * Math.cos(a), y, r * Math.sin(a)]);
  }
  return p;
}

export const ORB = {
  tilt: 0.36,
  restYaw: 0.6,
  light: norm([-0.55, 0.5, 0.67]), // upper left, toward the viewer
  find: [0.46, -0.1], // view space, y up: on the terminator, right of centre
  reach: 0.75,
  pull: 0.55, // gather: angular reach (rad) and pull strength
  count: { full: 620, small: 110 },
  base: { full: 0.012 * 2.9, small: 0.034 * 2.9 },
};
const FIND3 = [ORB.find[0], ORB.find[1], Math.sqrt(1 - ORB.find[0] ** 2 - ORB.find[1] ** 2)];
/** 0..1 across the find, for the spectrum ramp (plum > grow ice > save ember). */
export function findU(x, y, fr = 0.4) {
  return clamp(0.5 + ((x - ORB.find[0]) / (2 * fr)) * 1.6 - ((y - ORB.find[1]) / (2 * fr)) * 0.6);
}
export function view(p, yaw, tilt = ORB.tilt) {
  const s1 = Math.sin(yaw),
    c1 = Math.cos(yaw),
    sT = Math.sin(tilt),
    cT = Math.cos(tilt);
  const x1 = p[0] * c1 + p[2] * s1,
    z1 = -p[0] * s1 + p[2] * c1;
  return [x1, p[1] * cT - z1 * sT, p[1] * sT + z1 * cT];
}
export const shade = (v, l = ORB.light) => v[0] * l[0] + v[1] * l[1] + v[2] * l[2];
export function gatherPt(v, g) {
  const d = Math.acos(clamp(v[0] * FIND3[0] + v[1] * FIND3[1] + v[2] * FIND3[2], -1, 1));
  if (g <= 0 || d >= ORB.reach) return [v, 0, d];
  const k = ORB.pull * g * (1 - d / ORB.reach);
  return [
    norm([
      v[0] * (1 - k) + FIND3[0] * k,
      v[1] * (1 - k) + FIND3[1] * k,
      v[2] * (1 - k) + FIND3[2] * k,
    ]),
    g,
    d,
  ];
}
/**
 * The dots of one frame, in the unit disk (y up), radius in units of the sphere radius.
 * orbDots({level:'full'|'small', yaw, gather}) with gather=1 and yaw=0.6 is the logo mark.
 * Each dot: {x, y, z, r, role:'ink'|'find', u, w}  (u = spectrum position, w = find weight).
 */
export function orbDots({ level = "full", yaw = ORB.restYaw, gather = 1, n } = {}) {
  const N = n || ORB.count[level],
    base = ORB.base[level] * Math.sqrt(ORB.count[level] / N),
    out = [];
  for (const p of fib(N)) {
    const v0 = view(p, yaw);
    if (v0[2] < -0.15) continue;
    const [v, w, d] = gatherPt(v0, gather),
      dep = (v0[2] + 1) / 2;
    if (w > 0) {
      out.push({
        x: v[0],
        y: v[1],
        z: v[2],
        r: base * (0.8 + 0.6 * (1 - d / ORB.reach)),
        role: "find",
        u: findU(v[0], v[1], 0.4),
        w,
      });
      continue;
    }
    const sh = clamp(shade(v0) * 1.1);
    if (sh < 0.02) continue;
    out.push({
      x: v0[0],
      y: v0[1],
      z: v0[2],
      r: base * (0.45 + 0.55 * dep) * (0.6 + 0.4 * sh),
      role: "ink",
      u: 0,
      w: 0,
    });
  }
  return out;
}
