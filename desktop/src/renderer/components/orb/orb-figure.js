/* global document */
/* Where the orb's dots go to spell a figure ("$18,400"), and how thick the stroke is at each. */

export function figureTargets(text, W, H, count, R, family) {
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
