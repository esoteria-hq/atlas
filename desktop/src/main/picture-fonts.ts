// The typefaces a picture Atlas draws can name (resources/picture-fonts, each with its licence):
// its page loads nothing, so each one it names goes inside it.
import { readFileSync } from "node:fs";
import { join } from "node:path";

interface Face {
  file: string;
  weight: string;
  stretch?: string;
  /** Whether `<file>-italic` is there too. */
  italic?: true;
}

export const PICTURE_FACES: Readonly<Record<string, Face>> = {
  Archivo: { file: "archivo", weight: "100 900", stretch: "62% 125%" },
  "Bricolage Grotesque": { file: "bricolage-grotesque", weight: "200 800", stretch: "75% 100%" },
  Jost: { file: "jost", weight: "100 900" },
  Fraunces: { file: "fraunces", weight: "100 900", italic: true },
  "Bodoni Moda": { file: "bodoni-moda", weight: "400 900" },
  "EB Garamond": { file: "eb-garamond", weight: "400 800", italic: true },
  Ultra: { file: "ultra", weight: "400" },
  "Rubik Mono One": { file: "rubik-mono-one", weight: "400" },
  "Poiret One": { file: "poiret-one", weight: "400" },
  Fredoka: { file: "fredoka", weight: "300 700", stretch: "75% 125%" },
  Caveat: { file: "caveat", weight: "400 700" },
  Yellowtail: { file: "yellowtail", weight: "400" },
  "JetBrains Mono": { file: "jetbrains-mono", weight: "100 800" },
};

const FOLDER = join(__dirname, "..", "..", "resources", "picture-fonts");

const fromFolder = (file: string): string =>
  readFileSync(join(FOLDER, `${file}.woff2`)).toString("base64");

/** `html` with every face it names inside it, and each asked for up front: a face only canvas code
 * names would otherwise never load. */
export function withPictureFonts(
  html: string,
  read: (file: string) => string = fromFolder,
): string {
  const named = Object.entries(PICTURE_FACES).filter(([name]) => html.includes(name));
  if (named.length === 0) return html;
  const rules = named.flatMap(([name, face]) => [
    rule(name, face, "normal", read(face.file)),
    ...(face.italic ? [rule(name, face, "italic", read(`${face.file}-italic`))] : []),
  ]);
  const loads = named.map(([name]) => `document.fonts.load('16px "${name}"')`).join(";");
  const fonts = `<style>${rules.join("")}</style><script>${loads}</script>`;
  const start = /<head[^>]*>/i.exec(html) ?? /^\s*<!doctype[^>]*>/i.exec(html);
  if (!start) return fonts + html;
  const at = start.index + start[0].length;
  return html.slice(0, at) + fonts + html.slice(at);
}

function rule(name: string, face: Face, style: "normal" | "italic", data: string): string {
  const stretch = face.stretch ? `font-stretch:${face.stretch};` : "";
  return `@font-face{font-family:"${name}";src:url(data:font/woff2;base64,${data}) format("woff2");font-weight:${face.weight};${stretch}font-style:${style};font-display:block}`;
}
