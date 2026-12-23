// render.mjs <page.html> <out.png> <width> <height>: draws a page as the desktop app's
// picture.render does (the sealed policy, the bundled typefaces, twice the size) in the desktop's
// own Playwright Chromium, and prints what went wrong as JSON.
import { existsSync, readFileSync, writeFileSync } from "node:fs";
import { createRequire } from "node:module";
import { fileURLToPath } from "node:url";

const desktop = new URL("../../desktop/", import.meta.url);
const { chromium } = createRequire(new URL("package.json", desktop))("playwright-core");
const [page, out, width, height] = process.argv.slice(2);

const POLICY =
  "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; " +
  "img-src data: blob:; font-src data:; media-src data: blob:; form-action 'none'; base-uri 'none'";
const SEALED = "http://sealed.test/";

// The table picture-fonts.ts holds, read from it so the two never differ.
const table = readFileSync(new URL("src/main/picture-fonts.ts", desktop), "utf8");
const FACES = [
  ...table.matchAll(
    /^ {2}"?([A-Z][\w ]+?)"?: \{ file: "([\w-]+)", weight: "([\d ]+)"(?:, stretch: "([\d% ]+)")?(, italic: true)? \}/gm,
  ),
];
// What the app runs to find the picture's named parts and its words, read from it for the same
// reason.
const inApp = (file, name) =>
  new RegExp(`${name} = \`([\\s\\S]*)\`;`)
    .exec(readFileSync(new URL(`src/main/${file}`, desktop), "utf8"))[1]
    .replaceAll("\\\\", "\\");
const PARTS = inApp("picture-parts.ts", "PARTS");
const WORDS = inApp("picture-words.ts", "WORDS");
const font = (file) =>
  readFileSync(new URL(`resources/picture-fonts/${file}.woff2`, desktop)).toString("base64");
const rule = (name, file, weight, stretch, style) =>
  `@font-face{font-family:"${name}";src:url(data:font/woff2;base64,${font(file)}) format("woff2");` +
  `font-weight:${weight};${stretch ? `font-stretch:${stretch};` : ""}font-style:${style};font-display:block}`;

function withFonts(html) {
  const named = FACES.filter(([, name]) => html.includes(name));
  if (!named.length) return html;
  const css = named.map(
    ([, name, file, weight, stretch, italic]) =>
      rule(name, file, weight, stretch, "normal") +
      (italic ? rule(name, `${file}-italic`, weight, stretch, "italic") : ""),
  );
  const load = named.map(([, name]) => `document.fonts.load('16px "${name}"')`).join(";");
  const add = `<style>${css.join("")}</style><script>${load}</script>`;
  const start = /<head[^>]*>/i.exec(html) ?? /^\s*<!doctype[^>]*>/i.exec(html);
  if (!start) return add + html;
  const at = start.index + start[0].length;
  return html.slice(0, at) + add + html.slice(at);
}

if (!existsSync(page)) throw new Error(`no page ${page}`);
const browser = await chromium.launch({
  ...(process.env.CHROMIUM && { executablePath: process.env.CHROMIUM }),
  args: ["--use-angle=swiftshader", "--enable-unsafe-swiftshader", "--ignore-gpu-blocklist"],
});
const errors = new Set();
// A page whose shader never ends would keep this browser, and its cores, for good; Playwright kills
// the browser as this process exits.
const deadline = setTimeout(() => {
  console.log(JSON.stringify({ drawn: false, errors: ["it was still drawing after 2 minutes"] }));
  process.exit(0);
}, 120_000);
try {
  const context = await browser.newContext({
    viewport: { width: Number(width), height: Number(height) },
    deviceScaleFactor: 2,
  });
  const tab = await context.newPage();
  tab.on("pageerror", (error) => errors.add(`Uncaught ${error.message}`.slice(0, 300)));
  await tab.route("**/*", (route) =>
    route.request().url() === SEALED
      ? route.fulfill({
          contentType: "text/html; charset=utf-8",
          headers: { "content-security-policy": POLICY },
          body: withFonts(readFileSync(page, "utf8")),
        })
      : route.abort(),
  );
  await tab.goto(SEALED, { waitUntil: "load", timeout: 60_000 });
  const cutOff = await tab.evaluate(async () => {
    await document.fonts.ready;
    if (window.drawing) {
      await Promise.race([window.drawing, new Promise((late) => setTimeout(late, 45_000))]);
    }
    await new Promise((drawn) => requestAnimationFrame(() => requestAnimationFrame(drawn)));
    const cut = [];
    const walk = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
    while (walk.nextNode()) {
      const words = walk.currentNode.textContent.trim();
      if (!words || walk.currentNode.parentElement.closest("script,style,defs,title,desc")) continue;
      const range = document.createRange();
      range.selectNodeContents(walk.currentNode);
      const box = range.getBoundingClientRect();
      if (
        box.width &&
        (box.left < -2 || box.top < -2 || box.right > innerWidth + 2 || box.bottom > innerHeight + 2)
      )
        cut.push(words.slice(0, 80));
    }
    return cut;
  });
  const words = await tab.evaluate(WORDS);
  // As the desktop app does: Chromium leaves a square out of some drawings, so two have to agree.
  const seen = [];
  let shot = await tab.screenshot({ timeout: 90_000 });
  while (seen.length < 4 && !seen.some((one) => one.equals(shot))) {
    seen.push(shot);
    shot = await tab.screenshot({ timeout: 90_000 });
  }
  writeFileSync(out, shot);
  const parts = await tab.evaluate(PARTS);
  const said = { drawn: true, errors: [...errors].slice(0, 5), cut_off: cutOff, words, parts };
  console.log(JSON.stringify(said));
} catch (error) {
  console.log(JSON.stringify({ drawn: false, errors: [error.message.slice(0, 300), ...errors] }));
} finally {
  clearTimeout(deadline);
  await browser.close();
}
