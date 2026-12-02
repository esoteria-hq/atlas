// Where a plain Return acts, read from the source: the scanner the fresh-press inventory uses to
// find a Return handler the guard can't see as one (fresh-press-guard-inventory.test.ts). The guard
// refuses a held Return's repeats on a control that acts, in a one-line field and in anything marked
// `data-acts-on-return`; a Return read anywhere else must be one of those, or named with why not.

/** One source file, its comments blanked so a word in a comment never counts. */
export interface Source {
  name: string;
  text: string;
}

/** Blanks comments, keeping line numbers. */
export const code = (text: string) =>
  text.replace(/\/\*[\s\S]*?\*\//g, (c) => c.replace(/[^\n]/g, " ")).replace(/\/\/.*$/gm, "");

/** Reads the Return key. */
export const READS_RETURN = /["']Enter["']/;

/** The text of the balanced `{...}` starting at `from` (which is the `{`). */
function braced(text: string, from: number): string {
  let depth = 0;
  for (let i = from; i < text.length; i++) {
    const ch = text[i];
    if (ch === "{") depth++;
    else if (ch === "}") {
      depth--;
      if (depth === 0) return text.slice(from, i + 1);
    }
  }
  return text.slice(from);
}

/** Every JSX opening tag in `text`: its tag name, its attributes' text and its line. */
export function openingTags(text: string): { tag: string; attrs: string; line: number }[] {
  const tags: { tag: string; attrs: string; line: number }[] = [];
  const start = /<([A-Za-z][\w.]*)(?=[\s/>])/g;
  for (let m = start.exec(text); m; m = start.exec(text)) {
    // A type argument (`useRef<HTMLDivElement>`) or a comparison is not a tag.
    const before = text.slice(Math.max(0, m.index - 1), m.index);
    if (/[\w)\]]/.test(before)) continue;
    let i = m.index + m[0].length;
    let depth = 0;
    for (; i < text.length; i++) {
      const ch = text[i];
      if (ch === "{") depth++;
      else if (ch === "}") depth--;
      else if (ch === ">" && depth === 0) break;
    }
    tags.push({
      tag: m[1] ?? "",
      attrs: text.slice(m.index + m[0].length, i),
      line: text.slice(0, m.index).split("\n").length,
    });
  }
  return tags;
}

/** The expression a JSX attribute is given (`onKeyDown={...}`), or null. */
export function attribute(attrs: string, name: string): string | null {
  const at = attrs.search(new RegExp(`\\b${name}=\\{`));
  if (at < 0) return null;
  return braced(attrs, attrs.indexOf("{", at));
}

/** The names a file imports from another of `files`, each with that file's text. */
export function importsOf(file: Source, files: Source[]): Map<string, Source> {
  const found = new Map<string, Source>();
  const dir = file.name.split("/").slice(0, -1);
  const statement = /import\s+(?:type\s+)?\{([^}]*)\}\s+from\s+["'](\.[^"']+)["']/g;
  for (let m = statement.exec(file.text); m; m = statement.exec(file.text)) {
    const parts = [...dir];
    for (const step of (m[2] ?? "").split("/")) {
      if (step === "..") parts.pop();
      else if (step !== ".") parts.push(step);
    }
    const base = parts.join("/");
    const from = files.find((f) =>
      [`${base}.ts`, `${base}.tsx`, `${base}/index.ts`, `${base}/index.tsx`].includes(f.name),
    );
    if (!from) continue;
    for (const one of (m[1] ?? "").split(",")) {
      const local = one
        .trim()
        .split(/\s+as\s+/)
        .at(-1)
        ?.replace(/^type\s+/, "");
      if (local) found.set(local, from);
    }
  }
  return found;
}

/** The body of a function or constant `name` defined in `text`, roughly: from its definition to
 * the next one at the start of a line. */
function definition(text: string, name: string): string | null {
  const at = text.search(new RegExp(`(?:function\\s+${name}\\b|(?:const|let)\\s+${name}\\s*=)`));
  if (at < 0) return null;
  const rest = text.slice(at);
  const end = rest.slice(1).search(/\n(?:export\s+)?(?:function|const|let|class|interface|type)\s/);
  return end < 0 ? rest : rest.slice(0, end + 1);
}

/** Whether `expression` (a key handler) reads Return: in itself, through a function defined in its
 * file (one level), or through a name imported from a file that reads Return. */
export function handlerReadsReturn(expression: string, file: Source, files: Source[]): boolean {
  if (READS_RETURN.test(expression)) return true;
  const imported = importsOf(file, files);
  for (const name of new Set(expression.match(/\b[A-Za-z_$][\w$]*\b/g) ?? [])) {
    const from = imported.get(name);
    if (from) {
      const body = definition(from.text, name);
      if (READS_RETURN.test(body ?? from.text)) return true;
      continue;
    }
    const body = definition(file.text, name);
    if (body && READS_RETURN.test(body)) return true;
  }
  return false;
}

/** Tags that are a control that acts, or a field: the guard knows them without a mark. */
const KNOWN = /^(button|a|summary|input|select|textarea)$/;
const ACTING_ROLE =
  /\brole=["'](button|link|menuitem|menuitemradio|menuitemcheckbox|option|tab|checkbox|radio|switch)["']/;

/** Intrinsic elements that can take focus (a `tabIndex`, a role or `contentEditable`) and act on
 * a plain Return themselves, which the guard does not know as acting unless they are marked. */
export function unmarkedReturnElements(files: Source[]): string[] {
  return files.flatMap((file) =>
    openingTags(file.text).flatMap(({ tag, attrs, line }) => {
      if (!/^[a-z]/.test(tag) || KNOWN.test(tag) || ACTING_ROLE.test(attrs)) return [];
      if (!/\btabIndex=|\brole=|\bcontentEditable/.test(attrs)) return [];
      if (/data-acts-on-return/.test(attrs)) return [];
      const handler = attribute(attrs, "onKeyDown") ?? attribute(attrs, "onKeyDownCapture");
      if (!handler || !handlerReadsReturn(handler, file, files)) return [];
      return [`${file.name}:${line} <${tag}>`];
    }),
  );
}

/** Files drawing a multi-line field that read Return, themselves or through a key handler they
 * import, each said with whether it carries the mark. */
export function multiLineReturnFields(files: Source[]): string[] {
  const multiLine = /<textarea\b|<Textarea\b|<PromptField\b|contentEditable/;
  return files
    .filter((file) => multiLine.test(file.text))
    .filter(
      (file) =>
        READS_RETURN.test(file.text) ||
        openingTags(file.text).some(({ attrs }) => {
          const handler = attribute(attrs, "onKeyDown") ?? attribute(attrs, "onKeyDownCapture");
          return !!handler && handlerReadsReturn(handler, file, files);
        }),
    )
    .map((file) => `${file.name}${/data-acts-on-return/.test(file.text) ? " (marked)" : ""}`)
    .sort();
}
