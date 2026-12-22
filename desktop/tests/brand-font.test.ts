// Every build carries Satoshi: fetched from its maker, checked, kept, and swapped in for Hanken
// Grotesk, which a build falls back to only when Fontshare is out of reach, and a release never.
import { mkdtempSync, readdirSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { describe, expect, it, vi } from "vitest";
import { brandFontPlugin, satoshiFontsDir } from "../brand-font";

type Hook<T> = T | { handler: T } | undefined;
const fnOf = <T extends (...args: never[]) => unknown>(hook: Hook<T>): T =>
  typeof hook === "function" ? hook : (hook as { handler: T }).handler;

const cache = () => mkdtempSync(join(tmpdir(), "satoshi-cache-"));
const offline = () => Promise.reject(new Error("no network"));

describe("brandFontPlugin", () => {
  it("fetches nothing and changes nothing when Satoshi is off", async () => {
    const read = vi.fn(offline);
    expect(await satoshiFontsDir({ ATLAS_SATOSHI: "off" }, read)).toBeNull();
    expect(await brandFontPlugin({ ATLAS_SATOSHI: "off" }, read)).toEqual([]);
    expect(read).not.toHaveBeenCalled();
  });

  it("builds with Hanken Grotesk, and says so, when Fontshare is out of reach", async () => {
    const said = vi.spyOn(console, "warn").mockImplementation(() => undefined);
    expect(await brandFontPlugin({ XDG_CACHE_HOME: cache() }, offline)).toEqual([]);
    expect(said).toHaveBeenCalledWith(expect.stringMatching(/Hanken Grotesk.*no network/));
    said.mockRestore();
  });

  it("fails a build that requires Satoshi and can't get it", async () => {
    const env = { ATLAS_SATOSHI: "required", XDG_CACHE_HOME: cache() };
    await expect(brandFontPlugin(env, offline)).rejects.toThrow(/needs Satoshi.*no network/);
  });

  it("refuses a file that isn't the one it pins, and keeps none of it", async () => {
    const home = cache();
    const wrong = () => Promise.resolve(new TextEncoder().encode("another font"));
    await expect(
      satoshiFontsDir({ ATLAS_SATOSHI: "required", XDG_CACHE_HOME: home }, wrong),
    ).rejects.toThrow(/isn't the font this build pins/);
    expect(readdirSync(join(home, "atlas", "satoshi"))).toEqual([]);
  });

  it("throws when ATLAS_SATOSHI_FONTS_DIR is missing a weight", async () => {
    const dir = mkdtempSync(join(tmpdir(), "satoshi-incomplete-"));
    writeFileSync(join(dir, "satoshi-400.woff2"), "400");
    await expect(satoshiFontsDir({ ATLAS_SATOSHI_FONTS_DIR: dir })).rejects.toThrow(
      /satoshi-500\.woff2/,
    );
  });

  it("redirects font files, rewrites font-family strings, and rewires HTML preloads to Satoshi", async () => {
    const dir = mkdtempSync(join(tmpdir(), "satoshi-full-"));
    for (const weight of ["400", "500", "700"])
      writeFileSync(join(dir, `satoshi-${weight}.woff2`), weight);
    const [pre, post] = await brandFontPlugin({ ATLAS_SATOSHI_FONTS_DIR: dir });
    const resolveId = fnOf(pre?.resolveId as Hook<(s: string) => unknown>);
    const transform = fnOf(pre?.transform as Hook<(c: string, id: string) => unknown>);
    const htmlPre = fnOf(pre?.transformIndexHtml as Hook<(h: string) => string>);
    const htmlPost = fnOf(
      post?.transformIndexHtml as Hook<
        (h: string, ctx: { bundle?: Record<string, unknown> }) => string
      >,
    );

    expect(resolveId("../assets/fonts/hanken-grotesk-400.woff2")).toBe(
      join(dir, "satoshi-400.woff2"),
    );
    expect(resolveId("./assets/fonts/hanken-grotesk-500.woff2")).toBe(
      join(dir, "satoshi-500.woff2"),
    );
    expect(resolveId("../../assets/fonts/hanken-grotesk-700.woff2")).toBe(
      join(dir, "satoshi-700.woff2"),
    );
    expect(resolveId("./assets/brand/app-icon.png")).toBeNull();

    const css = transform(
      '@font-face { font-family: "Hanken Grotesk"; src: url("../assets/fonts/hanken-grotesk-400.woff2") format("woff2"); }',
      "/repo/desktop/src/renderer/app/main-window.css",
    ) as { code: string } | null;
    expect(css?.code).toContain('"Satoshi"');
    expect(css?.code).toContain("satoshi-400.woff2");
    expect(css?.code).not.toContain("Hanken Grotesk");
    expect(css?.code).not.toContain("hanken-grotesk-400");

    const js = transform(
      "const family = \"'Hanken Grotesk', -apple-system, sans-serif\";",
      "/repo/desktop/src/renderer/components/orb/atlas-orb.js",
    ) as { code: string } | null;
    expect(js?.code).toContain("'Satoshi'");
    expect(js?.code).not.toContain("Hanken Grotesk");

    const staged = htmlPre(
      '<link rel="preload" href="./assets/fonts/hanken-grotesk-500.woff2" as="font" />',
    );
    const finalHtml = htmlPost(staged, {
      bundle: { "assets/satoshi-500-abc123.woff2": {} },
    });
    expect(finalHtml).toContain('href="./assets/satoshi-500-abc123.woff2"');
    expect(finalHtml).not.toContain("hanken-grotesk");
  });
});
