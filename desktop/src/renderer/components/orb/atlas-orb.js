/* global matchMedia, document, performance, devicePixelRatio, requestAnimationFrame,
   cancelAnimationFrame, setTimeout, clearTimeout */
/* The Atlas orb (brand v6.6): one dot engine for the logo mark, the app orb and the website. */
import {
  NB,
  ORB,
  TAU,
  clamp,
  ease,
  ease2,
  ease3,
  fib,
  findU,
  frac,
  gatherPt,
  hex,
  hsh,
  mix,
  norm,
  rgba,
  rotX,
  rotY,
  shade,
  view,
} from "./orb-dots.js";
import { ORB_PALETTES, sheenAt, specAt } from "./orb-colours.js";
import { figureTargets } from "./orb-figure.js";

/** How long settle() eases the light to rest, and how long a new state blends in. */
export const SETTLE_MS = 300;
export const BLEND_MS = 700;

const YAW = {
  idle: 0.16,
  listening: 0.3,
  thinking: 0.5,
  speaking: 0.22,
  working: 0.3,
  held: 0,
  recording: 0.12,
  alerting: 0.16,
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
  alerting: 0.16,
  muted: 0.08,
  overnight: 0.1,
  verifying: 0.4,
  undo: 0.3,
  done: 0.05,
};
/** Atlas as a bead of dark glass, the same in the app and in the capsule. */
export const BEAD = Object.freeze({ ground: "void", level: "small", sheen: 0.85 });
export const ATLAS_ORB_STATES = Object.keys(YAW);

let reducedMotion = null;
const reduced = () => {
  if (reducedMotion === null)
    reducedMotion =
      typeof matchMedia === "function" && matchMedia("(prefers-reduced-motion: reduce)").matches;
  return reducedMotion;
};
const orbs = new Set();
const ticking = new Set();
let tick = 0;
let nap = 0;
/** An orb at rest turns slowly, so it is drawn a few times a second and the page sleeps between;
 * one that is turned, lit, heard or changing is drawn as smoothly as the hand moves. */
const CALM_MS = 1000 / 20,
  QUICK_MS = 1000 / 60;
function loop(now) {
  tick = 0;
  let wait = Infinity;
  for (const o of Array.from(ticking)) {
    const gap = o.gap();
    if (now - o.drawn >= gap - 3) {
      o.drawn = now;
      o.frame(now);
    }
    wait = Math.min(wait, gap - (now - o.drawn));
  }
  if (ticking.size) next(wait);
}
function next(wait) {
  clearTimeout(nap);
  nap = 0;
  if (tick) return;
  if (wait > 24) nap = setTimeout(() => ((nap = 0), next(0)), wait - 9);
  else tick = requestAnimationFrame(loop);
}
function startTicking(o) {
  ticking.add(o);
  next(0);
}
function stopTicking(o) {
  ticking.delete(o);
  if (ticking.size) return;
  clearTimeout(nap);
  nap = 0;
  if (tick) cancelAnimationFrame(tick);
  tick = 0;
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
    wanted = false,
    running = false,
    settling = null,
    last = 0,
    hideAt = null,
    born = performance.now() - (opts.intro ? 0 : 1e6);
  // What the hand does to it: a turn still to run out, a tip that rights itself, and where the
  // light comes from.
  let spin = 0,
    tip = 0,
    tipBy = 0,
    lamp = ORB.light,
    lampGoal = ORB.light,
    heard = 0;
  let fig = null,
    figS = 0,
    figGoal = 0,
    scrubP = null;
  const demoVoice = !!opts.demoVoice,
    family = opts.fontFamily || "'Hanken Grotesk', -apple-system, sans-serif";

  function build() {
    small = opts.level ? opts.level === "small" : size < 64;
    const n = opts.count || (small ? ORB.count.small : ORB.count.full);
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
          break;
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

  /** The small orb's dots hardly meet, so they need no order: those of one tone go down in one
   * stroke, a dozen or two in place of a hundred. */
  function dotted(out) {
    const tones = new Map();
    for (const p of out) {
      if (p.a < 0.02 || p.r < 0.25) continue;
      const tone =
        ((p.col[0] >> 3) << 15) |
        ((p.col[1] >> 3) << 10) |
        ((p.col[2] >> 3) << 5) |
        Math.min(31, Math.round(p.a * 31));
      const like = tones.get(tone);
      if (like) like.push(p);
      else tones.set(tone, [p]);
    }
    for (const like of tones.values()) {
      ctx.fillStyle = rgba(like[0].col, Math.min(1, like[0].a));
      ctx.beginPath();
      for (const p of like) {
        ctx.moveTo(p.px + p.r, p.py);
        ctx.arc(p.px, p.py, p.r, 0, TAU);
      }
      ctx.fill();
    }
  }

  let drawnWith = null;
  function draw(dt) {
    drawnWith?.(t);
    const W = canvas.width,
      H = canvas.height;
    if (W < 4) return;
    ctx.clearRect(0, 0, W, H);
    const P = ORB_PALETTES[ground] || ORB_PALETTES.paper,
      ink = hex(P.i),
      mono = Boolean(opts.monochrome) || ground === "void";
    if (opts.still) {
      st = 3;
      pst = 3;
      fade = 1;
    } else if (!reduced()) {
      const k = settling ? 1 - ease(clamp((performance.now() - settling.from) / settling.ms)) : 1;
      yaw += ((small ? YAW_SMALL : YAW)[state] ?? 0.16) * dt * k;
      const run = 1 - Math.exp(-dt * 9);
      yaw += spin * run;
      spin -= spin * run;
      tip += tipBy * run;
      tipBy -= tipBy * run;
      tip *= Math.exp(-dt * 2.6);
      if (lamp !== lampGoal) lamp = norm(mix(lamp, lampGoal, 1 - Math.exp(-dt * 7)));
      heard +=
        ((state === "listening" && voice ? clamp(voice.level) : 0) - heard) * Math.min(1, dt * 14);
      t += dt * k;
      st += dt;
      pst += dt;
      fade = Math.min(1, fade + dt / (BLEND_MS / 1000));
    } else {
      st = 3;
      fade = 1;
    }
    if (fig && scrubP === null)
      figS = reduced() ? figGoal : Math.min(figGoal, figS + dt * (figS < 0.6 ? 0.19 : 0.17));
    const now = performance.now();
    const ap = reduced() ? 1 : ease(clamp((now - born) / 1200)),
      gone = hideAt ? ease(clamp((now - hideAt) / 700)) : 0,
      ring = state === "undo";
    const R = Math.min(W, H) * (ring ? 0.3 : small ? 0.4 : opts.radius || 0.36) * (1 + 0.2 * heard),
      cx = W / 2,
      cy = H / 2;
    const lvl = small ? "small" : "full",
      baseU = ORB.base[lvl] * Math.sqrt(ORB.count[lvl] / pts.length) * (small ? 1 : 1);
    const f = ease(fade);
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
        v0 = view([p[0] / rad, p[1] / rad, p[2] / rad], yaw, ORB.tilt + tip),
        sd = seed[i];
      if (v0[2] < -0.15 && !rP) continue;
      const shine = opts.sheen && mono ? sheenAt(P, v0, lamp, t) : null;
      const [vg, fw, d] = gatherPt(v0, g),
        dep = (v0[2] + 1) / 2,
        sh = clamp(shade(v0, lamp) * 1.1);
      let x = (fw > 0 ? vg[0] : v0[0]) * rad,
        y = (fw > 0 ? vg[1] : v0[1]) * rad,
        z = fw > 0 ? vg[2] : v0[2];
      let r, col, a;
      if (fw > 0) {
        const rInk = sh < 0.02 ? 0 : baseU * (0.45 + 0.55 * dep) * (0.6 + 0.4 * sh),
          rFind = baseU * (0.8 + 0.6 * (1 - d / ORB.reach));
        r = rInk + (rFind - rInk) * fw;
        const fc = mono ? ink : book ? hex(P[book]) : specAt(P, findU(vg[0], vg[1], 0.4));
        col = mix(ink, fc, fw);
        a = 1;
      } else {
        if (sh < 0.02 && !small) continue;
        r = baseU * (0.45 + 0.55 * dep) * (0.6 + 0.4 * sh);
        if (small) r = Math.max(r, baseU * 0.4);
        col = shine
          ? mix(ink, shine[0], shine[1] * opts.sheen)
          : !mono && colKey
            ? mix(ink, hex(P[colKey]), w)
            : ink;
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
      if (!fig.T)
        Object.assign(fig, figureTargets(fig.text, W, H, Math.round(out.length * 0.8), R, family));
      const order = out.slice().sort((a, b) => a.px - b.px),
        T = fig.T,
        K = T.length,
        step = order.length / K,
        used = new Set(),
        bc = mono ? ink : fig.book === "save" ? hex(P.save) : hex(P.grow),
        edge = mono ? ink : hex(P.plum);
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
    for (const p of out) if (p.back) p.a *= rP;
    if (small && !fig) dotted(out);
    else out.sort((a, b) => a.z - b.z);
    for (const p of small && !fig ? [] : out) {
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
    drawn: 0,
    gap() {
      const moved =
        fade < 1 ||
        settling ||
        hideAt ||
        fig ||
        (state !== "idle" && gatherFor(state, st) < 1) ||
        Math.abs(spin) + Math.abs(tipBy) > 0.03 ||
        Math.abs(lamp[0] - lampGoal[0]) + Math.abs(lamp[1] - lampGoal[1]) > 0.02 ||
        performance.now() - born < 1200;
      return moved ? QUICK_MS : CALM_MS;
    },
    frame(now) {
      if (!running) return;
      const dt = Math.min(0.08, (now - last) / 1000);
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
        draw(0);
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
  /** Ease the light to rest over `ms`, then stop: for an orb the user is not looking at. */
  function settle(ms = SETTLE_MS) {
    wanted = false;
    if (!running) return;
    if (settling) return;
    settling = { from: performance.now(), ms };
    self.frame(settling.from);
    next(0);
  }
  orbs.add(self);
  watchScreen();
  resume();

  return {
    setState(s) {
      if (s === state || !(s in YAW)) return;
      // From where it has turned to by now, not from its last calm drawing.
      const at = performance.now();
      if (running) self.frame(at);
      prev = state;
      pst = st;
      state = s;
      st = 0;
      fade = 0;
      if (running) next(0);
      else draw(0);
    },
    state: () => state,
    /** alerting's colour: 'grow' (cobalt), 'save' (oxblood) or null (the spectrum, as in the
     * logo). */
    setBook(b) {
      book = b || null;
    },
    /** Live mic frames while listening: { level: 0..1 }. null = no voice. */
    setVoice(frame) {
      voice = frame;
    },
    /** Called as each frame is drawn, with the orb's own time: what moves with it moves in it. */
    onFrame(run) {
      drawnWith = run;
    },
    /** Turned by a hand, in radians: across, and over. It runs out and rights itself. */
    roll(across, over = 0) {
      if (reduced()) return;
      spin = clamp(spin + across, -9, 9);
      tipBy = clamp(tipBy + over, -1.2, 1.2);
    },
    /** Lit from a side of it (x right, y up, each -1 to 1); null for its own light. */
    lit(x, y) {
      lampGoal = x === null ? ORB.light : norm([x * 0.95, y * 0.95, 0.62]);
    },
    /** The dots become a figure, e.g. amount("$18,400", {book:"grow"}). release() brings them
     * back. */
    amount(text, o = {}) {
      fig = { text, book: o.book || "grow", solid: !!o.solid, dotA: o.dotA, dotB: o.dotB, T: null };
      figS = 0;
      figGoal = 0.6;
      if (!running) draw(0);
    },
    release() {
      if (fig) figGoal = 1;
    },
    /** Drop the figure once release() has finished, so the orb can leave alerting without a jump
     * (call it while still alerting, then setState). */
    clear() {
      fig = null;
      scrubP = null;
    },
    /** Drive the story from 0..1 (0 orb, .25 gathered, .5 figure, .78 figure held, 1 orb with
     * the find). */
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
