// Draw the Atlas app icon from the orb engine: the logo frame (orbDots, yaw 0.6, gathered) on the ink
// tile, in the ink palette esoteria.ai's own icon uses. Writes desktop/build/icon.icns (Mac) and
// desktop/build/icon.png (Windows, 1024 px), the menu bar's mark (renderMark) and the capsule's
// mark (renderCapsuleMark). Below 64 px the icon takes the engine's small-size
// orb, as the favicon does. Run on a Mac (iconutil) after the orb's geometry or palette changes.
import { execFileSync } from "node:child_process";
import { mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { deflateSync } from "node:zlib";
import { ORB_PALETTES, orbDots } from "../desktop/src/renderer/components/orb/atlas-orb.js";

const root = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const out = join(root, "desktop", "build");
const P = ORB_PALETTES.ink;
const hex = (h) => [1, 3, 5].map((i) => parseInt(h.slice(i, i + 2), 16));
const mix = (a, b, t) => a.map((v, i) => v + (b[i] - v) * t);
// The find's spectrum, plum > cobalt > oxblood, as the engine colours it (specAt).
function spectrum(u) {
  const c = [hex(P.plum), hex(P.cobalt), hex(P.ox)], q = Math.min(1, Math.max(0, u)) * 2, j = Math.min(1, Math.floor(q));
  return mix(c[j], c[j + 1], q - j);
}

// Apple's grid: an 824 px rounded square inside the 1024 px canvas; the orb at the engine's radius (0.36).
function render(size) {
  const s = size / 1024, x0 = 100 * s, w = 824 * s, rx = 185 * s, c = 512 * s, R = 0.36 * w;
  const ground = hex(P.g), ink = hex(P.i);
  const dots = orbDots({ level: size < 64 ? "small" : "full", yaw: 0.6, gather: 1 })
    .sort((a, b) => a.z - b.z)
    .map((d) => ({ x: c + d.x * R, y: c - d.y * R, r: d.r * R, col: d.role === "find" ? mix(ink, spectrum(d.u), d.w) : ink }));
  // Each pixel takes k x k samples; a grid of cells keeps each sample's dot check short.
  const k = size >= 512 ? 4 : size >= 128 ? 6 : 8, cell = Math.max(1, Math.ceil(size / 32)), cols = Math.ceil(size / cell);
  const grid = Array.from({ length: cols * cols }, () => []);
  for (const d of dots)
    for (let gy = Math.max(0, Math.floor((d.y - d.r) / cell)); gy <= Math.min(cols - 1, Math.floor((d.y + d.r) / cell)); gy++)
      for (let gx = Math.max(0, Math.floor((d.x - d.r) / cell)); gx <= Math.min(cols - 1, Math.floor((d.x + d.r) / cell)); gx++) grid[gy * cols + gx].push(d);
  const inTile = (x, y) => {
    const dx = Math.max(x0 + rx - x, 0, x - (x0 + w - rx)), dy = Math.max(x0 + rx - y, 0, y - (x0 + w - rx));
    return dx * dx + dy * dy <= rx * rx && x >= x0 && x <= x0 + w && y >= x0 && y <= x0 + w;
  };
  const px = Buffer.alloc(size * size * 4);
  for (let y = 0; y < size; y++)
    for (let x = 0; x < size; x++) {
      const near = grid[Math.min(cols - 1, Math.floor(y / cell)) * cols + Math.min(cols - 1, Math.floor(x / cell))];
      let r = 0, g = 0, b = 0, a = 0;
      for (let sy = 0; sy < k; sy++)
        for (let sx = 0; sx < k; sx++) {
          const fx = x + (sx + 0.5) / k, fy = y + (sy + 0.5) / k;
          if (!inTile(fx, fy)) continue;
          let col = ground;
          for (const d of near) if ((fx - d.x) ** 2 + (fy - d.y) ** 2 <= d.r * d.r) col = d.col;
          r += col[0]; g += col[1]; b += col[2]; a++;
        }
      const i = (y * size + x) * 4;
      if (a) px.set([r / a, g / a, b / a, (255 * a) / (k * k)].map(Math.round), i);
    }
  return png(size, px);
}

// The menu bar's mark (desktop/resources/trayIcon.png and @2x): the same logo frame, the small-size
// orb, its dots alone in black on clear, a template image macOS tints for a light or dark bar. 22 pt
// square, the orb 18 pt across, as Apple's menu bar extras sit.
function renderMark(size) {
  const c = size / 2, R = (size * 9) / 22;
  const dots = orbDots({ level: "small", yaw: 0.6, gather: 1 }).map((d) => ({ x: c + d.x * R, y: c - d.y * R, r: d.r * R }));
  const k = 8, px = Buffer.alloc(size * size * 4);
  for (let y = 0; y < size; y++)
    for (let x = 0; x < size; x++) {
      let hit = 0;
      for (let sy = 0; sy < k; sy++)
        for (let sx = 0; sx < k; sx++) {
          const fx = x + (sx + 0.5) / k, fy = y + (sy + 0.5) / k;
          if (dots.some((d) => (fx - d.x) ** 2 + (fy - d.y) ** 2 <= d.r * d.r)) hit++;
        }
      px[(y * size + x) * 4 + 3] = Math.round((255 * hit) / (k * k));
    }
  return png(size, px);
}

// The capsule's mark (desktop/src/renderer/assets/brand/mark-small-ink.svg), shown as the capsule
// closes: the same logo frame as the icon, the small-size orb at the menu bar's proportions, in the
// ink palette for the ink capsule.
function renderCapsuleMark() {
  const c = 50, R = (100 * 9) / 22, f = (n) => +n.toFixed(2);
  const toHex = (col) => "#" + col.map((v) => Math.round(v).toString(16).padStart(2, "0")).join("").toUpperCase();
  const ink = hex(P.i);
  const circles = orbDots({ level: "small", yaw: 0.6, gather: 1 })
    .sort((a, b) => a.z - b.z)
    .map((d) => {
      const col = d.role === "find" ? mix(ink, spectrum(d.u), d.w) : ink;
      return `<circle cx="${f(c + d.x * R)}" cy="${f(c - d.y * R)}" r="${f(d.r * R)}" fill="${toHex(col)}"/>`;
    });
  return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100" width="100" height="100">${circles.join("")}</svg>\n`;
}

const CRC = Array.from({ length: 256 }, (_, n) => {
  for (let i = 0; i < 8; i++) n = n & 1 ? 0xedb88320 ^ (n >>> 1) : n >>> 1;
  return n >>> 0;
});
const crc = (buf) => (buf.reduce((c, byte) => CRC[(c ^ byte) & 0xff] ^ (c >>> 8), 0xffffffff) ^ 0xffffffff) >>> 0;
function chunk(type, data) {
  const body = Buffer.concat([Buffer.from(type), data]), len = Buffer.alloc(4), sum = Buffer.alloc(4);
  len.writeUInt32BE(data.length);
  sum.writeUInt32BE(crc(body));
  return Buffer.concat([len, body, sum]);
}
function png(size, px) {
  const head = Buffer.alloc(13);
  head.writeUInt32BE(size, 0);
  head.writeUInt32BE(size, 4);
  head.set([8, 6, 0, 0, 0], 8); // 8-bit RGBA
  const rows = Buffer.concat(Array.from({ length: size }, (_, y) => Buffer.concat([Buffer.from([0]), px.subarray(y * size * 4, (y + 1) * size * 4)])));
  return Buffer.concat([Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]), chunk("IHDR", head), chunk("IDAT", deflateSync(rows, { level: 9 })), chunk("IEND", Buffer.alloc(0))]);
}

const iconset = join(mkdtempSync(join(tmpdir(), "atlas-icon-")), "icon.iconset");
execFileSync("mkdir", [iconset]);
const drawn = new Map();
const at = (size) => drawn.get(size) ?? drawn.set(size, render(size)).get(size);
for (const pt of [16, 32, 128, 256, 512]) {
  writeFileSync(join(iconset, `icon_${pt}x${pt}.png`), at(pt));
  writeFileSync(join(iconset, `icon_${pt}x${pt}@2x.png`), at(pt * 2));
}
execFileSync("iconutil", ["-c", "icns", iconset, "-o", join(out, "icon.icns")]);
writeFileSync(join(out, "icon.png"), at(1024));
rmSync(dirname(iconset), { recursive: true, force: true });
const resources = join(root, "desktop", "resources");
writeFileSync(join(resources, "trayIcon.png"), renderMark(22));
writeFileSync(join(resources, "trayIcon@2x.png"), renderMark(44));
writeFileSync(join(root, "desktop", "src", "renderer", "assets", "brand", "mark-small-ink.svg"), renderCapsuleMark());
console.log(`Wrote ${join(out, "icon.icns")}, icon.png, the menu bar's trayIcon.png and @2x, and the capsule's mark`);
