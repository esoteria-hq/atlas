// Build-time Satoshi font swap: keeps Hanken Grotesk in the open-source tree while allowing
// official release builds (ATLAS_SATOSHI_FONTS_DIR=/path/to/fonts) to bundle Satoshi .woff2.
import { existsSync } from "node:fs";
import { join, resolve } from "node:path";
import type { Plugin } from "vite";

const WEIGHTS = ["400", "500", "700"] as const;
const HANKEN_URL =
  /(?:\.\.?\/)+(?:src\/renderer\/)?assets\/fonts\/hanken-grotesk-(400|500|700)\.woff2/g;
const HANKEN_FILE = /(?:^|\/)hanken-grotesk-(400|500|700)\.woff2(?:\?.*)?$/;
const CODE_FILE = /\.(?:css|js|mjs|ts|tsx)(?:\?.*)?$/;
const PRELOAD_TOKEN = /__ATLAS_SATOSHI_PRELOAD_(400|500|700)__/g;

const toPosix = (file: string): string => file.replaceAll("\\", "/");

export function satoshiFontsDir(env: NodeJS.ProcessEnv = process.env): string | null {
  const raw = env.ATLAS_SATOSHI_FONTS_DIR?.trim();
  if (!raw) return null;
  const dir = resolve(raw);
  for (const weight of WEIGHTS) {
    const file = join(dir, `satoshi-${weight}.woff2`);
    if (!existsSync(file))
      throw new Error(`ATLAS_SATOSHI_FONTS_DIR is missing satoshi-${weight}.woff2 in ${dir}`);
  }
  return dir;
}

export function brandFontPlugin(env: NodeJS.ProcessEnv = process.env): Plugin[] {
  const dir = satoshiFontsDir(env);
  if (!dir) return [];
  const satoshiPath = (weight: string) => toPosix(join(dir, `satoshi-${weight}.woff2`));
  return [
    {
      name: "atlas-brand-font-pre",
      enforce: "pre",
      resolveId(source) {
        const match = HANKEN_FILE.exec(source);
        return match ? join(dir, `satoshi-${match[1]}.woff2`) : null;
      },
      transformIndexHtml: {
        order: "pre",
        handler(html) {
          return html.replace(
            HANKEN_URL,
            (_, weight: string) => `__ATLAS_SATOSHI_PRELOAD_${weight}__`,
          );
        },
      },
      transform(code, id) {
        if (!CODE_FILE.test(id)) return null;
        if (!code.includes("Hanken Grotesk") && !code.includes("hanken-grotesk-")) return null;
        const next = code
          .replaceAll("Hanken Grotesk", "Satoshi")
          .replace(HANKEN_URL, (_, weight: string) => satoshiPath(weight));
        return { code: next, map: null };
      },
    },
    {
      name: "atlas-brand-font-post",
      enforce: "post",
      transformIndexHtml: {
        order: "post",
        handler(html, ctx) {
          const files = Object.keys(ctx.bundle ?? {});
          return html.replace(PRELOAD_TOKEN, (_, weight: string) => {
            const emitted = files.find((f) =>
              new RegExp(`satoshi-${weight}[^/]*\\.woff2$`).test(f),
            );
            return emitted ? `./${emitted}` : `./assets/satoshi-${weight}.woff2`;
          });
        },
      },
    },
  ];
}
