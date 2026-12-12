// Build-time Satoshi font swap: no-op by default in open-source builds, swaps to Satoshi when
// ATLAS_SATOSHI_FONTS_DIR points to a folder with satoshi-{400,500,700}.woff2.
import { mkdtempSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { describe, expect, it } from "vitest";
import { brandFontPlugin, satoshiFontsDir } from "../brand-font";

type Hook<T> = T | { handler: T } | undefined;
const fnOf = <T extends (...args: never[]) => unknown>(hook: Hook<T>): T =>
  typeof hook === "function" ? hook : (hook as { handler: T }).handler;

describe("brandFontPlugin", () => {
  it("is a no-op when ATLAS_SATOSHI_FONTS_DIR is unset", () => {
    expect(satoshiFontsDir({})).toBeNull();
    expect(brandFontPlugin({})).toEqual([]);
  });

  it("throws when ATLAS_SATOSHI_FONTS_DIR is missing a weight", () => {
    const dir = mkdtempSync(join(tmpdir(), "satoshi-incomplete-"));
    writeFileSync(join(dir, "satoshi-400.woff2"), "400");
    expect(() => satoshiFontsDir({ ATLAS_SATOSHI_FONTS_DIR: dir })).toThrow(/satoshi-500\.woff2/);
  });

  it("redirects font files, rewrites font-family strings, and rewires HTML preloads to Satoshi", () => {
    const dir = mkdtempSync(join(tmpdir(), "satoshi-full-"));
    for (const weight of ["400", "500", "700"])
      writeFileSync(join(dir, `satoshi-${weight}.woff2`), weight);
    const [pre, post] = brandFontPlugin({ ATLAS_SATOSHI_FONTS_DIR: dir });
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
