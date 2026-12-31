// The orb's colours on each ground, and the sheen on a dark one.
import { clamp, hex, mix } from "./orb-dots.js";

export const ORB_PALETTES = {
  paper: {
    g: "#F3F2F4",
    i: "#121117",
    hi: "#121117",
    plum: "#5B2A63",
    grow: "#68C4FF",
    save: "#FF8A3D",
    rec: "#E23D28",
  },
  ink: {
    g: "#09090D",
    i: "#EDEBF0",
    hi: "#FFFFFF",
    plum: "#A970B6",
    grow: "#68C4FF",
    save: "#FF8A3D",
    rec: "#FF5A44",
  },
  white: {
    g: "#121117",
    i: "#FFFFFF",
    hi: "#FFFFFF",
    plum: "#C99AD4",
    grow: "#68C4FF",
    save: "#FF8A3D",
    rec: "#FF5A44",
  },
};
ORB_PALETTES.void = ORB_PALETTES.ink;
export function specAt(P, u) {
  const c = [hex(P.plum), hex(P.grow), hex(P.save)],
    q = clamp(u) * 2,
    j = Math.min(1, Math.floor(q));
  return mix(c[j], c[j + 1], q - j);
}
/** The sheen on a dark orb, as on a bubble: the spectrum lies across the light, strongest where the
 * ball turns away from the eye, and slides as the ball is lit or time goes by. */
export function sheenAt(P, v, lamp, t) {
  const l = Math.hypot(lamp[0], lamp[1]) || 1,
    along = (v[0] * lamp[0] + v[1] * lamp[1]) / l,
    across = (-v[0] * lamp[1] + v[1] * lamp[0]) / l;
  const u = 0.5 - 0.42 * along + 0.24 * Math.sin(across * 2.4 + t * 0.55),
    rim = Math.pow(1 - clamp(v[2]), 0.8);
  return [specAt(P, u), clamp(0.22 + 0.9 * rim)];
}
