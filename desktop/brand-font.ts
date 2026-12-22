// Satoshi, the brand's one face, in every build. Its licence (ITF Free Font License 2.0) lets Atlas
// embed it in the app and its own pages but not share the font's files, so they are never in this
// public repo: a build fetches them from Fontshare, checks each against its hash, keeps them in the
// computer's cache, and swaps them in for Hanken Grotesk, whose open licence lets it sit here.
//
//   ATLAS_SATOSHI=required           a build without Satoshi fails (releases)
//   ATLAS_SATOSHI=off                Hanken Grotesk, and nothing is fetched
//   ATLAS_SATOSHI_FONTS_DIR=<dir>    satoshi-400, -500 and -700.woff2 from here instead
//
// With neither set, a computer that can't reach Fontshare builds with Hanken Grotesk and says so.
import { createHash } from "node:crypto";
import { existsSync, mkdirSync, readFileSync, renameSync, writeFileSync } from "node:fs";
import { homedir } from "node:os";
import { join, resolve } from "node:path";
import type { Plugin } from "vite";

const CDN = "https://cdn.fontshare.com/wf";
const FILES = {
  "400": {
    path: "TTX2Z3BF3P6Y5BQT3IV2VNOK6FL22KUT/7QYRJOI3JIMYHGY6CH7SOIFRQLZOLNJ6/KFIAZD4RUMEZIYV6FQ3T3GP5PDBDB6JY.woff2",
    sha256: "50dca57f0b77918e0fb7dac998c3f5ef6b0c2a29657da97658a04f98ac532fc5",
  },
  "500": {
    path: "P2LQKHE6KA6ZP4AAGN72KDWMHH6ZH3TA/ZC32TK2P7FPS5GFTL46EU6KQJA24ZYDB/7AHDUZ4A7LFLVFUIFSARGIWCRQJHISQP.woff2",
    sha256: "af02a72246f53ad49c44a591921edbd39ec8258a03d8cc2e0532aa1e497e85b4",
  },
  "700": {
    path: "LAFFD4SDUCDVQEXFPDC7C53EQ4ZELWQI/PXCT3G6LO6ICM5I3NTYENYPWJAECAWDD/GHM6WVH6MILNYOOCXHXB5GTSGNTMGXZR.woff2",
    sha256: "353a7fbfb4475f0c31470a7449226006cb64211c71055ca9db860a8acdaa9f68",
  },
} as const;
const WEIGHTS = ["400", "500", "700"] as const;
const FETCH_WAITS_MS = 15_000;

const HANKEN_URL =
  /(?:\.\.?\/)+(?:src\/renderer\/)?assets\/fonts\/hanken-grotesk-(400|500|700)\.woff2/g;
const HANKEN_FILE = /(?:^|\/)hanken-grotesk-(400|500|700)\.woff2(?:\?.*)?$/;
const CODE_FILE = /\.(?:css|js|mjs|ts|tsx)(?:\?.*)?$/;
const PRELOAD_TOKEN = /__ATLAS_SATOSHI_PRELOAD_(400|500|700)__/g;

const toPosix = (file: string): string => file.replaceAll("\\", "/");

/** Reads one address's bytes; a test gives its own. */
export type ReadBytes = (url: string) => Promise<Uint8Array>;

const fromTheWeb: ReadBytes = async (url) => {
  const answer = await fetch(url, { signal: AbortSignal.timeout(FETCH_WAITS_MS) });
  if (!answer.ok) throw new Error(`${url} answered ${answer.status}`);
  return new Uint8Array(await answer.arrayBuffer());
};

const isTheFile = (bytes: Uint8Array, weight: keyof typeof FILES): boolean =>
  createHash("sha256").update(bytes).digest("hex") === FILES[weight].sha256;

function givenDir(raw: string): string {
  const dir = resolve(raw);
  for (const weight of WEIGHTS)
    if (!existsSync(join(dir, `satoshi-${weight}.woff2`)))
      throw new Error(`ATLAS_SATOSHI_FONTS_DIR is missing satoshi-${weight}.woff2 in ${dir}`);
  return dir;
}

/** The folder holding Satoshi's three weights, fetched into the cache if they aren't there; null
 * when this build is to use Hanken Grotesk. */
export async function satoshiFontsDir(
  env: NodeJS.ProcessEnv = process.env,
  read: ReadBytes = fromTheWeb,
): Promise<string | null> {
  const raw = env.ATLAS_SATOSHI_FONTS_DIR?.trim();
  if (raw) return givenDir(raw);
  if (env.ATLAS_SATOSHI === "off") return null;
  const dir = join(env.XDG_CACHE_HOME?.trim() || join(homedir(), ".cache"), "atlas", "satoshi");
  try {
    mkdirSync(dir, { recursive: true });
    await Promise.all(
      WEIGHTS.map(async (weight) => {
        const file = join(dir, `satoshi-${weight}.woff2`);
        if (existsSync(file) && isTheFile(readFileSync(file), weight)) return;
        const url = `${CDN}/${FILES[weight].path}`;
        const bytes = await read(url);
        if (!isTheFile(bytes, weight)) throw new Error(`${url} isn't the font this build pins`);
        // Two builds may fetch at once: each writes its own file, and the rename is one step.
        const partial = `${file}.${process.pid}.${Math.random().toString(36).slice(2)}`;
        writeFileSync(partial, bytes);
        renameSync(partial, file);
      }),
    );
    return dir;
  } catch (error) {
    const why = error instanceof Error ? error.message : String(error);
    if (env.ATLAS_SATOSHI === "required")
      throw new Error(`This build needs Satoshi and couldn't get it: ${why}`, { cause: error });
    console.warn(`atlas: building with Hanken Grotesk, since Satoshi couldn't be fetched (${why})`);
    return null;
  }
}

export async function brandFontPlugin(
  env: NodeJS.ProcessEnv = process.env,
  read: ReadBytes = fromTheWeb,
): Promise<Plugin[]> {
  const dir = await satoshiFontsDir(env, read);
  if (!dir) return [];
  const satoshiPath = (weight: string) => toPosix(join(dir, `satoshi-${weight}.woff2`));
  return [
    {
      name: "atlas-brand-font-pre",
      enforce: "pre",
      // The dev server serves only the workspace's own folders; the fonts are in the cache.
      configResolved(config) {
        config.server.fs.allow.push(dir);
      },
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
