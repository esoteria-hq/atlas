/* global matchMedia, document, performance, devicePixelRatio, requestAnimationFrame, cancelAnimationFrame */
/* ============================================================
   THE ATLAS ORB, Appearance identity (brand v5). v2, 2026-10-09.

   ONE ENGINE FOR EVERY RENDER (Akash, 2026-10-09: "no deviation"):
   the logo mark, the app orb, the website hero and every marketing
   render come from the geometry in this file. The logo kit is
   exported from orbDots() (export-mark.mjs); the app and the site
   draw the same dots live.

   The geometry: a sphere of dots on the golden-angle spiral, tilted
   0.36 rad, lit from the upper left. The find sits fixed in view
   space on the terminator, right of centre (0.46, -0.10). Gathering
   pulls the dots within 0.75 rad of the find in toward it; those
   dots take the find colour (the spectrum, or the book colour when
   a book is set). That gathered frame, at yaw 0.6, IS the logo.

   TWO SCALES (Akash 2026-10-09): below 64 px most states are told by
   light passing over still dots (the Round 4 light language); 64 px
   and up, by dot motion. Alerting looks the same at every size: the
   gather, so the favicon and the app orb agree.

   DROP-IN for the shipped mount: createAtlasOrb(canvas, {size, state,
   ground, book}) returns the createDotsOrb handle shape (setState,
   state, setVoice, handoff, resize, pause, resume, dispose) plus:
     settle(ms)                    ease the light to rest over ms (300), then stop
     setBook('grow'|'save'|null)   alerting's colour (null = spectrum)
     amount(text, {book})          the dots become a figure ("$18,400")
     release()                     the figure returns to the orb
     clear()                       drop the figure (after release, while alerting)
     scrub(p)                      drive the find > figure > orb story
                                   from 0..1 (scroll-linked on the site)

   States: idle, listening, thinking, speaking, working, held,
   recording, alerting, muted, overnight, verifying, undo, done.
   ============================================================ */

const TAU = Math.PI * 2,
  GOLD = Math.PI * (3 - Math.sqrt(5)),
  NB = 5;
const clamp = (x, a = 0, b = 1) => Math.max(a, Math.min(b, x));
const ease = (t) => 1 - Math.pow(1 - t, 3);
const ease2 = (t) => (t < 0.5 ? 2 * t * t : 1 - Math.pow(-2 * t + 2, 2) / 2);
const ease3 = (t) => (t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2);
const frac = (x) => x - Math.floor(x);
const hex = (h) => [
  parseInt(h.slice(1, 3), 16),
  parseInt(h.slice(3, 5), 16),
  parseInt(h.slice(5, 7), 16),
];
const mix = (a, b, t) => [
  a[0] + (b[0] - a[0]) * t,
  a[1] + (b[1] - a[1]) * t,
  a[2] + (b[2] - a[2]) * t,
];
const rgba = (c, a) => `rgba(${c[0] | 0},${c[1] | 0},${c[2] | 0},${a})`;
const hsh = (i, k = 1) => {
  const x = Math.sin(i * 12.9898 + k * 78.233) * 43758.5453;
  return x - Math.floor(x);
};
const rotY = (p, a) => {
  const s = Math.sin(a),
    c = Math.cos(a);
  return [p[0] * c + p[2] * s, p[1], -p[0] * s + p[2] * c];
};
const rotX = (p, a) => {
  const s = Math.sin(a),
    c = Math.cos(a);
  return [p[0], p[1] * c - p[2] * s, p[1] * s + p[2] * c];
};
const norm = (p) => {
  const l = Math.hypot(p[0], p[1], p[2]) || 1;
  return [p[0] / l, p[1] / l, p[2] / l];
};
function fib(n) {
  const p = [];
  for (let i = 0; i < n; i++) {
    const y = 1 - (2 * (i + 0.5)) / n,
      r = Math.sqrt(1 - y * y),
      a = i * GOLD;
    p.push([r * Math.cos(a), y, r * Math.sin(a)]);
  }
  return p;
}

/* ---------------------------------------------------------------- the canonical geometry */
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
/** 0..1 across the find, for the spectrum ramp (plum > cobalt > oxblood). */
export function findU(x, y, fr = 0.4) {
  return clamp(0.5 + ((x - ORB.find[0]) / (2 * fr)) * 1.6 - ((y - ORB.find[1]) / (2 * fr)) * 0.6);
}
function view(p, yaw, tilt = ORB.tilt) {
  const s1 = Math.sin(yaw),
    c1 = Math.cos(yaw),
    sT = Math.sin(tilt),
    cT = Math.cos(tilt);
  const x1 = p[0] * c1 + p[2] * s1,
    z1 = -p[0] * s1 + p[2] * c1;
  return [x1, p[1] * cT - z1 * sT, p[1] * sT + z1 * cT];
}
const shade = (v) => v[0] * ORB.light[0] + v[1] * ORB.light[1] + v[2] * ORB.light[2];
/** Gather one view-space point toward the find by g (0..1). Returns [point, weight 0..1] (weight = how much it belongs to the find). */
function gatherPt(v, g) {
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

/* Brand tokens (system/tokens/brand.css is the source; keep in step). */
export const ORB_PALETTES = {
  paper: {
    g: "#F3F2F4",
    i: "#121117",
    hi: "#121117",
    plum: "#5B2A63",
    cobalt: "#2440FF",
    ox: "#5A1F22",
    rec: "#E23D28",
  },
  ink: {
    g: "#09090D",
    i: "#EDEBF0",
    hi: "#FFFFFF",
    plum: "#A970B6",
    cobalt: "#6C85FF",
    ox: "#D06B73",
    rec: "#FF5A44",
  },
  white: {
    g: "#121117",
    i: "#FFFFFF",
    hi: "#FFFFFF",
    plum: "#C99AD4",
    cobalt: "#8EA2FF",
    ox: "#E08C93",
    rec: "#FF5A44",
  },
};
function specAt(P, u) {
  const c = [hex(P.plum), hex(P.cobalt), hex(P.ox)],
    q = clamp(u) * 2,
    j = Math.min(1, Math.floor(q));
  return mix(c[j], c[j + 1], q - j);
}
const YAW = {
  idle: 0.16,
  listening: 0.3,
  thinking: 0.5,
  speaking: 0.22,
  working: 0.3,
  held: 0,
  recording: 0.12,
  alerting: 0.06,
  muted: 0.06,
  overnight: 0.04,
  verifying: 0.12,
  undo: 0.14,
  done: 0.05,
};
const YAW_SMALL = {
  idle: 0.35,
  listening: 0.45,
  thinking: 1.6,
  speaking: 0.8,
  working: 0.9,
  held: 0,
  recording: 0.3,
  alerting: 0,
  muted: 0.08,
  overnight: 0.1,
  verifying: 0.4,
  undo: 0.3,
  done: 0.05,
};
export const ATLAS_ORB_STATES = Object.keys(YAW);

/* What every orb on the page shares (Apple HIG audit items 6a to 6c, 2026-10-14):
   - one ticker: a single requestAnimationFrame draws every running orb, each from its own clock,
     so a page of orbs costs one frame callback, not one per orb;
   - Reduce Motion, followed live: turned on, every orb draws one still frame and stops; turned
     off, the orbs that were asked to run move again;
   - the screen's pixel ratio, followed live: moved to another display, every orb rebuilds its
     backing store so the dots stay sharp.
   The watches are armed by the first createAtlasOrb, never at import, so orbDots() stays pure. */
let reducedMotion = null;
const reduced = () => {
  if (reducedMotion === null)
    reducedMotion =
      typeof matchMedia === "function" && matchMedia("(prefers-reduced-motion: reduce)").matches;
  return reducedMotion;
};
const orbs = new Set(); // every orb not yet disposed
const ticking = new Set(); // the orbs the ticker draws this frame
let tick = 0;
function loop(now) {
  tick = 0;
  for (const o of Array.from(ticking)) o.frame(now);
  if (ticking.size) tick = requestAnimationFrame(loop);
}
function startTicking(o) {
  ticking.add(o);
  if (!tick) tick = requestAnimationFrame(loop);
}
function stopTicking(o) {
  ticking.delete(o);
  if (!ticking.size && tick) {
    cancelAnimationFrame(tick);
    tick = 0;
  }
}
let watching = false;
function watchScreen() {
  if (watching || typeof matchMedia !== "function") return;
  watching = true;
  const motion = matchMedia("(prefers-reduced-motion: reduce)");
  reducedMotion = motion.matches;
  motion.addEventListener?.("change", (e) => {
    reducedMotion = e.matches;
    for (const o of Array.from(orbs)) o.motionChanged();
  });
  const armRatio = () => {
    const dpr = (typeof devicePixelRatio === "number" && devicePixelRatio) || 1;
    matchMedia(`(resolution: ${dpr}dppx)`).addEventListener?.(
      "change",
      () => {
        for (const o of Array.from(orbs)) o.rescale();
        armRatio(); // the query named the old ratio: ask again about the new one
      },
      { once: true },
    );
  };
  armRatio();
}

/* Figure targets: the text drawn in the page's typeface, sampled on a hex grid; each target carries
   its depth inside the stroke (0 edge .. 1 core) so the figure reads as a halftone, not an LED sign. */
function figureTargets(text, W, H, count, R, family) {
  const oc = document.createElement("canvas");
  oc.width = W;
  oc.height = H;
  const x = oc.getContext("2d");
  let fs = H * 0.52;
  x.font = `500 ${fs}px ${family}`;
  const tw = x.measureText(text).width;
  fs *= Math.min(1, Math.min(W * 0.86, R * 2.9) / tw);
  x.font = `500 ${fs}px ${family}`;
  x.textAlign = "center";
  x.textBaseline = "middle";
  x.fillStyle = "#000";
  x.fillText(text, W / 2, H / 2);
  const img = x.getImageData(0, 0, W, H).data,
    at = (a, b) => a >= 0 && b >= 0 && a < W && b < H && img[((b | 0) * W + (a | 0)) * 4 + 3] > 128;
  let ink = 0;
  for (let i = 3; i < img.length; i += 16) if (img[i] > 128) ink++;
  ink *= 4;
  let g = Math.max(2, Math.sqrt(ink / count));
  const T = [];
  for (let k = 0; k < 8; k++) {
    T.length = 0;
    for (let yy = g / 2; yy < H; yy += g * 0.866)
      for (let xx = ((Math.round(yy / (g * 0.866)) % 2) * g) / 2 + g / 2; xx < W; xx += g)
        if (at(xx, yy)) T.push([xx, yy]);
    if (T.length > count * 1.03) g *= 1.05;
    else if (T.length < count * 0.93) g *= 0.96;
    else break;
  }
  const maxR = g * 3.2;
  for (const t of T) {
    let m = maxR;
    for (let k = 0; k < 8; k++) {
      const a = (k * Math.PI) / 4;
      for (let s = g * 0.5; s < maxR; s += g * 0.5)
        if (!at(t[0] + Math.cos(a) * s, t[1] + Math.sin(a) * s)) {
          m = Math.min(m, s);
          break;
        }
    }
    t.push(m);
  }
  const mx = Math.max(...T.map((t) => t[2]), 1e-6);
  for (const t of T) t[2] = Math.min(1, t[2] / (mx * 0.75));
  return { T: T.sort((a, b) => a[0] - b[0]), g };
}

export function createAtlasOrb(canvas, opts = {}) {
  const ctx = canvas.getContext("2d");
  let size = opts.size || canvas.getBoundingClientRect().width || 34;
  let ground = opts.ground || "paper";
  let small, pts, meta, seed;
  let state = opts.state || "idle",
    prev = null,
    fade = 1,
    st = 0,
    pst = 0,
    t = opts.from && opts.from.t != null ? opts.from.t : hsh(size, 7) * 20,
    yaw = opts.from && opts.from.yaw != null ? opts.from.yaw : ORB.restYaw;
  let book = opts.book === undefined ? null : opts.book,
    voice = null,
    wanted = false, // resume() asked for motion and pause() has not taken it back
    running = false, // on the shared ticker
    settling = null, // {from, ms}: the light easing to rest before the loop stops
    last = 0,
    hideAt = null,
    born = performance.now() - (opts.intro ? 0 : 1e6);
  let fig = null,
    figS = 0,
    figGoal = 0,
    scrubP = null; // the figure story position (0..1) and where it is heading
  const demoVoice = !!opts.demoVoice,
    family = opts.fontFamily || "'Plus Jakarta Sans', -apple-system, sans-serif";

  function build() {
    small = size < 64;
    const n = small ? ORB.count.small : ORB.count.full; // the logo's exact counts, so any frozen frame IS the logo
    pts = fib(n);
    meta = pts.map((p) => ({
      yb: Math.min(NB - 1, Math.floor(((p[1] + 1) / 2) * NB)),
      xb: Math.min(NB - 1, Math.floor(((p[0] + 1) / 2) * NB)),
      lat: Math.asin(p[1]),
      lon: Math.atan2(p[2], p[0]),
    }));
    seed = pts.map((_, i) => hsh(i, 3));
    const d = Math.min(2, (typeof devicePixelRatio === "number" && devicePixelRatio) || 1);
    const r = canvas.getBoundingClientRect(),
      cw = opts.fill ? Math.max(1, r.width) : size,
      ch = opts.fill ? Math.max(1, r.height) : size;
    canvas.width = Math.round(cw * d);
    canvas.height = Math.round(ch * d);
    if (!opts.fill && !canvas.style.width) {
      canvas.style.width = size + "px";
      canvas.style.height = size + "px";
    }
    if (fig) fig.T = null;
  }
  build();

  const level = () =>
    voice
      ? clamp(voice.level)
      : demoVoice
        ? clamp(
            0.22 +
              0.78 *
                Math.abs(Math.sin(t * 2.3) * Math.sin(t * 0.9 + 1)) *
                (0.65 + 0.35 * Math.sin(t * 7.1)),
          )
        : 0.25;

  /* motion: where a dot sits (object space) and how it is lit/coloured, per state. Alerting's
     geometry is the gather, applied in view space in draw(), so it matches the logo exactly. */
  function ev(S, i, tt) {
    const p0 = pts[i],
      m = meta[i],
      sd = seed[i];
    let p = p0,
      v = 1,
      col = null,
      w = 0,
      sz = 1;
    const sc = (k) => [p0[0] * k, p0[1] * k, p0[2] * k];
    if (small) {
      const band = (f) => clamp((f - 0.42) / 0.5);
      const lit = band(
        0.5 + 0.5 * Math.sin((p0[0] * 1.9 + p0[1] * 1.2 + p0[2] * 0.7) * 2.6 - tt * 0.9),
      );
      v = 0.58 + 0.42 * lit;
      switch (S) {
        case "listening": {
          const L = level(),
            d = Math.acos(clamp(p0[2], -1, 1)),
            rip = 0.5 + 0.5 * Math.sin(d * 7 - tt * 8);
          v = 0.55 + 0.45 * clamp((1 - d / 1.6) * (0.4 + 0.6 * L) * (0.55 + 0.45 * rip));
          break;
        }
        case "thinking": {
          const f1 = band(
              0.5 + 0.5 * Math.sin((p0[0] * 1.9 + p0[1] * 1.2 + p0[2] * 0.7) * 3 - tt * 3.4),
            ),
            f2 = band(
              0.5 + 0.5 * Math.sin((-p0[0] * 0.8 + p0[1] * 1.7 - p0[2] * 1.1) * 3 - tt * 2.8),
            );
          const f = Math.max(f1, f2);
          v = 0.55 + 0.45 * f;
          col = "plum";
          w = 0.45 + 0.6 * f;
          break;
        }
        case "speaking": {
          const u = frac((1 - p0[1]) / 2 - tt * 0.55);
          const f = Math.exp(-Math.pow((u - 0.5) * 4, 2));
          v = 0.55 + 0.45 * f;
          col = "plum";
          w = 0.4 + 0.6 * f;
          break;
        }
        case "working": {
          const dd = Math.atan2(Math.sin(m.lon - tt * 1.6), Math.cos(m.lon - tt * 1.6)),
            sw = Math.exp(-dd * dd * 2.4);
          v = 0.55 + 0.45 * sw;
          col = "plum";
          w = 0.4 + 0.65 * sw;
          break;
        }
        case "held":
          v =
            0.3 +
            0.25 *
              clamp(
                (0.5 + 0.5 * Math.sin((p0[0] * 1.9 + p0[1] * 1.2 + p0[2] * 0.7) * 2.6) - 0.42) /
                  0.5,
              );
          break;
        case "alerting":
          v = opts.still ? 1 : 0.72 + 0.28 * lit;
          break; // the gather holds; light keeps passing over it, so it is alive
        case "verifying": {
          const scan = frac(tt / 1.8) * 2.4 - 1.2,
            f = Math.exp(-Math.pow((p0[1] - -scan) * 3, 2));
          v = 0.55 + 0.45 * f;
          col = "plum";
          w = 0.55 * f;
          break;
        }
        case "done":
          v = opts.still ? 0.95 : 0.8 + 0.2 * lit;
          break;
        case "recording":
          v = 0.5;
          break;
        case "overnight":
          v = 0.22 + 0.2 * lit;
          sz = 0.85;
          break;
        case "muted": {
          const d = Math.abs(p0[0] * 0.7 + p0[1] * 0.7);
          v = d < 0.2 ? 0.04 : 0.4;
          break;
        }
        case "undo":
          v = 0.45 + 0.3 * lit;
          break;
      }
      return [p0, v, col, w, sz];
    }
    switch (S) {
      case "idle":
        p = sc(1 + 0.018 * Math.sin(tt * 0.8));
        break;
      case "listening": {
        const L = level();
        const r =
          1 +
          0.14 *
            L *
            (0.5 + 0.5 * Math.sin(m.lat * 7 - tt * 9 + sd * 0.6)) *
            (0.65 + 0.35 * Math.sin(m.lon * 3 + tt * 4));
        p = sc(r);
        v = 0.6 + 0.4 * L;
        break;
      }
      case "thinking": {
        const ph = Math.floor(tt / 0.9) % 2,
          env = Math.sin(Math.PI * frac(tt / 0.9)),
          a = env * 0.75 * Math.sin(tt * 2.6 + (ph ? m.xb : m.yb) * 1.5);
        p = ph ? rotX(p0, a) : rotY(p0, a);
        col = "plum";
        w = 0.85;
        break;
      }
      case "speaking": {
        let la = ((((m.lat + Math.PI / 2 - tt * 0.9) % Math.PI) + Math.PI) % Math.PI) - Math.PI / 2;
        const r = Math.cos(la);
        p = [r * Math.cos(m.lon), Math.sin(la), r * Math.sin(m.lon)];
        const u = (la + Math.PI / 2) / Math.PI;
        v = 0.85 * Math.pow(1 - Math.abs(la) / (Math.PI / 2), 0.4) + 0.15;
        col = "plum";
        w = clamp(u * 1.2);
        break;
      }
      case "working": {
        const slot = 1.6,
          k = Math.floor(tt / slot),
          f = frac(tt / slot),
          ang = ease2(clamp(f / 0.8)) * TAU,
          ax = k % 2,
          bd = (k * 3) % NB;
        const on = ax ? m.xb === bd : m.yb === bd;
        if (on) {
          p = ax ? rotX(p0, ang) : rotY(p0, ang);
          col = "plum";
          w = 0.95;
          sz = 1.1;
        } else {
          v = 0.6;
          col = "plum";
          w = 0.25;
        }
        break;
      }
      case "held":
        if (m.yb === 2) p = rotY(p0, 0.62);
        v = 0.55;
        break;
      case "recording":
        p = sc(1 + 0.05 * Math.sin(tt * 4.5 - m.lat * 5));
        v = 0.7;
        break;
      case "alerting": {
        const pu = opts.still ? 1 : 1 + 0.012 * Math.sin(tt * 2);
        p = sc(pu);
        break;
      }
      case "verifying": {
        const scan = frac(tt / 2.2) * 2 - 1,
          k = clamp((scan - p0[1]) * 3 + 0.5),
          lq = Math.round(m.lat / (Math.PI / 10)) * (Math.PI / 10),
          la = m.lat + (lq - m.lat) * k,
          r = Math.cos(la);
        p = [r * Math.cos(m.lon), Math.sin(la), r * Math.sin(m.lon)];
        v = 0.6 + 0.4 * k;
        col = "plum";
        w = 0.3 * (1 - k);
        break;
      }
      case "undo":
        v = 0.7;
        break;
      case "done":
        p = sc(1 + 0.05 * Math.sin((Math.min(st, 0.6) / 0.6) * Math.PI));
        break;
      case "overnight":
        v = 0.45;
        sz = 0.8;
        break;
      case "muted": {
        const d = Math.abs(p0[0] * 0.7 + p0[1] * 0.7);
        if (d < 0.13) {
          p = sc(1.3);
          v = 0.04;
        } else v = 0.6;
        break;
      }
    }
    return [p, v, col, w, sz];
  }

  function gatherFor(S, sst) {
    return S === "alerting" ? ease(clamp(sst / 0.9)) : 0;
  }

  function draw(dt) {
    const W = canvas.width,
      H = canvas.height;
    if (W < 4) return;
    ctx.clearRect(0, 0, W, H);
    const P = ORB_PALETTES[ground] || ORB_PALETTES.paper,
      ink = hex(P.i);
    if (opts.still) {
      st = 3;
      pst = 3;
      fade = 1;
    } else if (!reduced()) {
      // settling, the light slows to a stop instead of halting (HIG always-on: "transition motion
      // to a resting state"); a state blend under way still finishes at full speed
      const k = settling ? 1 - ease(clamp((performance.now() - settling.from) / settling.ms)) : 1;
      yaw += ((small ? YAW_SMALL : YAW)[state] ?? 0.16) * dt * k;
      t += dt * k;
      st += dt;
      pst += dt;
      fade = Math.min(1, fade + dt / 0.7);
    } else {
      st = 3;
      fade = 1;
    }
    if (fig && scrubP === null)
      figS = reduced() ? figGoal : Math.min(figGoal, figS + dt * (figS < 0.6 ? 0.19 : 0.17)); // amount(): ~3.2 s to the figure; release(): ~2.4 s back to the orb, holding the find
    const now = performance.now();
    const ap = reduced() ? 1 : ease(clamp((now - born) / 1200)),
      gone = hideAt ? ease(clamp((now - hideAt) / 700)) : 0,
      ring = state === "undo";
    const R = Math.min(W, H) * (ring ? 0.3 : small ? 0.4 : opts.radius || 0.36),
      cx = W / 2,
      cy = H / 2;
    const lvl = small ? "small" : "full",
      baseU = ORB.base[lvl] * Math.sqrt(ORB.count[lvl] / pts.length) * (small ? 1 : 1);
    const f = ease(fade);
    // the figure story: gather in, become the figure, hold, return (scrub drives it directly when set)
    let g = gatherFor(state, st),
      gPrev = prev ? gatherFor(prev, pst) : 0;
    g = prev ? gPrev + (g - gPrev) * f : g;
    let rP = 0;
    if (fig) {
      const s = scrubP !== null ? scrubP : figS;
      const gIn = ease(clamp(s / 0.25)),
        rIn = ease3(clamp((s - 0.28) / 0.22)),
        rOut = ease3(clamp((s - 0.78) / 0.22));
      g = Math.max(g, gIn);
      rP = rIn * (1 - rOut);
    }
    const out = [];
    for (let i = 0; i < pts.length; i++) {
      let [p, v, colKey, w, sz] = ev(state, i, t);
      if (f < 1 && prev) {
        const q = ev(prev, i, t);
        p = [
          q[0][0] + (p[0] - q[0][0]) * f,
          q[0][1] + (p[1] - q[0][1]) * f,
          q[0][2] + (p[2] - q[0][2]) * f,
        ];
        v = q[1] + (v - q[1]) * f;
        if (!colKey) {
          colKey = q[2];
          w = q[3] * (1 - f);
        }
        sz = q[4] + (sz - q[4]) * f;
      }
      const rad = Math.hypot(p[0], p[1], p[2]) || 1,
        v0 = view([p[0] / rad, p[1] / rad, p[2] / rad], yaw),
        sd = seed[i];
      if (v0[2] < -0.15 && !rP) continue;
      const [vg, fw, d] = gatherPt(v0, g),
        dep = (v0[2] + 1) / 2,
        sh = clamp(shade(v0) * 1.1);
      let x = (fw > 0 ? vg[0] : v0[0]) * rad,
        y = (fw > 0 ? vg[1] : v0[1]) * rad,
        z = fw > 0 ? vg[2] : v0[2];
      let r, col, a;
      if (fw > 0) {
        const rInk = sh < 0.02 ? 0 : baseU * (0.45 + 0.55 * dep) * (0.6 + 0.4 * sh),
          rFind = baseU * (0.8 + 0.6 * (1 - d / ORB.reach));
        r = rInk + (rFind - rInk) * fw;
        const fc =
          book === "grow"
            ? hex(P.cobalt)
            : book === "save"
              ? hex(P.ox)
              : specAt(P, findU(vg[0], vg[1], 0.4));
        col = mix(ink, fc, fw);
        a = 1;
      } else {
        if (sh < 0.02 && !small) continue;
        r = baseU * (0.45 + 0.55 * dep) * (0.6 + 0.4 * sh);
        if (small) r = Math.max(r, baseU * 0.4);
        col = colKey ? mix(ink, hex(P[colKey]), w) : ink;
        a = small ? clamp(v) : clamp(0.35 + 0.65 * v);
      }
      r *= sz;
      let px = cx + x * R,
        py = cy - y * R;
      let sc2 = 1;
      if (ap < 1) sc2 = 1 + (1 - ap) * (0.5 + sd * 1.6);
      if (gone) sc2 *= 1 + gone * (0.3 + sd * 1.2);
      px = cx + (px - cx) * sc2;
      py = cy + (py - cy) * sc2;
      a *= ap * (1 - gone);
      out.push({ px, py, z, r: r * R, col, a, back: v0[2] < -0.15 });
    }
    if (rP > 0 && fig) {
      // the dots become the figure (front dots first, left to right)
      if (!fig.T)
        Object.assign(fig, figureTargets(fig.text, W, H, Math.round(out.length * 0.8), R, family));
      const order = out.slice().sort((a, b) => a.px - b.px),
        T = fig.T,
        K = T.length,
        step = order.length / K,
        used = new Set(),
        bc = fig.book === "save" ? hex(P.ox) : hex(P.cobalt),
        edge = hex(P.plum);
      for (let k = 0; k < K; k++) {
        const p = order[Math.min(order.length - 1, Math.floor(k * step))];
        used.add(p);
        const tg = T[k],
          dl = ease(clamp(rP * 1.3 - (k / K) * 0.3)),
          core = tg[2];
        p.px += (tg[0] - p.px) * dl;
        p.py += (tg[1] - p.py) * dl;
        p.r += (fig.g * ((fig.dotA || 0.22) + (fig.dotB || 0.26) * core) - p.r) * dl;
        p.a += (1 - p.a) * dl;
        p.col = mix(p.col, fig.solid ? bc : mix(edge, bc, clamp(0.35 + core * 1.4)), dl);
        p.z += (2 - p.z) * dl;
      }
      for (const p of out)
        if (!used.has(p)) {
          p.a *= Math.max(0, 1 - rP * 2.4);
          p.r *= 1 - 0.6 * rP;
        }
      for (const p of out) if (p.back && !used.has(p)) p.a = 0;
    }
    for (const p of out) if (p.back) p.a *= rP; // the far side only ever appears as part of the figure
    out.sort((a, b) => a.z - b.z);
    for (const p of out) {
      if (p.a < 0.02 || p.r < 0.25) continue;
      ctx.fillStyle = rgba(p.col, Math.min(1, p.a));
      ctx.beginPath();
      ctx.arc(p.px, p.py, p.r, 0, TAU);
      ctx.fill();
    }
    if (state === "recording") {
      const pu = 0.8 + 0.2 * Math.sin(t * 4);
      ctx.fillStyle = rgba(hex(P.rec), 0.95 * ap * (1 - gone));
      ctx.beginPath();
      ctx.arc(cx, cy, R * (small ? 0.2 : 0.1) * pu, 0, TAU);
      ctx.fill();
    }
    if (ring) {
      const rem = 1 - frac(st / (opts.undoSeconds || 120)),
        n = small ? 16 : 44;
      for (let k = 0; k < n; k++) {
        if (k / n > rem) continue;
        const a = -Math.PI / 2 + (k * TAU) / n;
        ctx.fillStyle = rgba(ink, 0.85);
        ctx.beginPath();
        ctx.arc(
          cx + Math.cos(a) * R * 1.4,
          cy + Math.sin(a) * R * 1.4,
          Math.max(0.7, R * (small ? 0.06 : 0.026)),
          0,
          TAU,
        );
        ctx.fill();
      }
    }
  }

  const self = {
    frame(now) {
      if (!running) return;
      const dt = Math.min(0.05, (now - last) / 1000);
      last = now;
      draw(dt);
      if (settling && performance.now() - settling.from >= settling.ms && fade >= 1) {
        settling = null;
        stop();
      }
    },
    motionChanged() {
      if (reduced()) {
        stop();
        settling = null;
        draw(0); // the still frame
      } else if (wanted) run();
    },
    rescale() {
      build();
      draw(0);
    },
  };
  function run() {
    if (running || reduced()) return;
    running = true;
    last = performance.now();
    startTicking(self);
  }
  function stop() {
    running = false;
    stopTicking(self);
  }
  function resume() {
    wanted = true;
    settling = null;
    if (running || reduced()) {
      draw(0);
      return;
    }
    run();
  }
  function pause() {
    wanted = false;
    settling = null;
    stop();
  }
  /** Ease the light to rest over `ms`, then stop: for an orb the rep is not looking at. */
  function settle(ms = 300) {
    wanted = false;
    if (!running) return;
    if (!settling) settling = { from: performance.now(), ms };
  }
  orbs.add(self);
  watchScreen();
  resume();

  return {
    setState(s) {
      if (s === state || !(s in YAW)) return;
      prev = state;
      pst = st;
      state = s;
      st = 0;
      fade = 0;
      if (!running) draw(0);
    },
    state: () => state,
    /** alerting's colour: 'grow' (cobalt), 'save' (oxblood) or null (the spectrum, as in the logo). */
    setBook(b) {
      book = b || null;
    },
    /** Live mic frames while listening: { level: 0..1 }. null = no voice. */
    setVoice(frame) {
      voice = frame;
    },
    /** The dots become a figure, e.g. amount("$18,400", {book:"grow"}). release() brings them back. */
    amount(text, o = {}) {
      fig = { text, book: o.book || "grow", solid: !!o.solid, dotA: o.dotA, dotB: o.dotB, T: null };
      figS = 0;
      figGoal = 0.6;
      if (!running) draw(0);
    },
    release() {
      if (fig) figGoal = 1;
    },
    /** Drop the figure once release() has finished, so the orb can leave alerting without a jump (call it while still alerting, then setState). */
    clear() {
      fig = null;
      scrubP = null;
    },
    /** Drive the story from 0..1 (0 orb, .25 gathered, .5 figure, .78 figure held, 1 orb with the find). */
    scrub(p) {
      scrubP = p === null ? null : clamp(p);
      if (!running) draw(0);
    },
    handoff: () => ({ state, t, yaw }),
    resize(s) {
      if (s) size = s;
      build();
      draw(0);
    },
    setGround(g) {
      ground = g;
      draw(0);
    },
    appear() {
      hideAt = null;
      born = performance.now();
      resume();
    },
    vanish() {
      hideAt = performance.now();
    },
    pause,
    resume,
    settle,
    dispose() {
      pause();
      orbs.delete(self);
      ctx.clearRect(0, 0, canvas.width, canvas.height);
    },
  };
}
