import { readFileSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { MarkdownCodeBlock } from "../../src/renderer/components/markdown-code";
import {
  colourLines,
  type Coloured,
  normalizeCodeLanguage,
  peekColourLines,
} from "../../src/renderer/lib/code-colours";
import { setTheme } from "../../src/renderer/store/theme";

const REPO_LIGHT_KEYWORD = "#CF222E";
const REPO_DARK_KEYWORD = "#FF7B72";

/** A computer so busy that `ms` pass each time the clock is read. */
function busyComputer(ms: number) {
  let now = 1_800_000_000_000;
  return vi.spyOn(Date, "now").mockImplementation(() => (now += ms));
}

const textOf = (runs: Coloured[] | undefined) => runs?.map((run) => run.text).join("");
const colourOf = (runs: Coloured[] | undefined, word: string) =>
  runs?.find((run) => run.text.trim() === word)?.color;

afterEach(() => {
  vi.restoreAllMocks();
  vi.useRealTimers();
  setTheme("light");
});

describe("normalizeCodeLanguage", () => {
  it("normalizes supported aliases and language- prefixes", () => {
    expect(normalizeCodeLanguage("ts")).toEqual({
      shikiLang: "typescript",
      displayLabel: "typescript",
    });
    expect(normalizeCodeLanguage("language-TS")).toEqual({
      shikiLang: "typescript",
      displayLabel: "typescript",
    });
    expect(normalizeCodeLanguage("tsx")).toEqual({ shikiLang: "tsx", displayLabel: "tsx" });
    expect(normalizeCodeLanguage("js")).toEqual({
      shikiLang: "javascript",
      displayLabel: "javascript",
    });
    expect(normalizeCodeLanguage("jsx")).toEqual({
      shikiLang: "javascript",
      displayLabel: "jsx",
    });
    expect(normalizeCodeLanguage("py")).toEqual({ shikiLang: "python", displayLabel: "python" });
    expect(normalizeCodeLanguage("yml")).toEqual({ shikiLang: "yaml", displayLabel: "yaml" });
    expect(normalizeCodeLanguage("md")).toEqual({
      shikiLang: "markdown",
      displayLabel: "markdown",
    });
    expect(normalizeCodeLanguage("bash")).toEqual({
      shikiLang: "shellscript",
      displayLabel: "bash",
    });
    expect(normalizeCodeLanguage("shell")).toEqual({
      shikiLang: "shellscript",
      displayLabel: "shell",
    });
    expect(normalizeCodeLanguage("sh")).toEqual({ shikiLang: "shellscript", displayLabel: "sh" });
    expect(normalizeCodeLanguage("zsh")).toEqual({
      shikiLang: "shellscript",
      displayLabel: "zsh",
    });
    expect(normalizeCodeLanguage("json")).toEqual({ shikiLang: "json", displayLabel: "json" });
    expect(normalizeCodeLanguage("html")).toEqual({ shikiLang: "html", displayLabel: "html" });
    expect(normalizeCodeLanguage("css")).toEqual({ shikiLang: "css", displayLabel: "css" });
    expect(normalizeCodeLanguage("sql")).toEqual({ shikiLang: "sql", displayLabel: "sql" });
    expect(normalizeCodeLanguage("rust")).toEqual({ shikiLang: "rust", displayLabel: "rust" });
    expect(normalizeCodeLanguage("rs")).toEqual({ shikiLang: "rust", displayLabel: "rust" });
    expect(normalizeCodeLanguage("go")).toEqual({ shikiLang: "go", displayLabel: "go" });
    expect(normalizeCodeLanguage("diff")).toEqual({ shikiLang: "diff", displayLabel: "diff" });
  });

  it("returns null shikiLang while preserving displayLabel for unknown languages", () => {
    expect(normalizeCodeLanguage("elixir")).toEqual({
      shikiLang: null,
      displayLabel: "elixir",
    });
    expect(normalizeCodeLanguage("language-GraphQL")).toEqual({
      shikiLang: null,
      displayLabel: "graphql",
    });
  });

  it("returns nulls when unlabeled or empty", () => {
    expect(normalizeCodeLanguage(undefined)).toEqual({ shikiLang: null, displayLabel: null });
    expect(normalizeCodeLanguage("")).toEqual({ shikiLang: null, displayLabel: null });
    expect(normalizeCodeLanguage("   ")).toEqual({ shikiLang: null, displayLabel: null });
    expect(normalizeCodeLanguage("language-")).toEqual({ shikiLang: null, displayLabel: null });
  });
});

describe("colourLines", () => {
  it("tokenizes light and dark themes with distinct keyword colors", async () => {
    const light = await colourLines("const answer = 42;", "ts", "light");
    const dark = await colourLines("const answer = 42;", "ts", "dark");
    const defaultLight = await colourLines("const answer = 42;", "ts");

    const lightConst = light[0]?.find((token) => token.text === "const");
    const darkConst = dark[0]?.find((token) => token.text === "const");

    expect(lightConst?.color).toBe(REPO_LIGHT_KEYWORD);
    expect(darkConst?.color).toBe(REPO_DARK_KEYWORD);
    expect(defaultLight).toBe(light);
  }, 15_000);

  it("supports rust, go, diff, and shellscript aliases", async () => {
    const rust = await colourLines("fn main() {}", "rust", "light");
    const go = await colourLines("func main() {}", "go", "light");
    const diff = await colourLines("+added\n-removed", "diff", "light");
    const bash = await colourLines("echo hello", "bash", "light");

    expect(rust[0]?.some((token) => token.text === "fn" && Boolean(token.color))).toBe(true);
    expect(go[0]?.some((token) => token.text === "func" && Boolean(token.color))).toBe(true);
    expect(diff.flat().some((token) => Boolean(token.color))).toBe(true);
    expect(bash[0]?.some((token) => Boolean(token.color))).toBe(true);
  }, 15_000);

  it("returns plain lines without throwing for unsupported languages or empty text", async () => {
    const unknown = await colourLines("a\nb", "unknownlang", "light");
    expect(unknown).toEqual([
      [{ text: "a", italic: false, bold: false }],
      [{ text: "b", italic: false, bold: false }],
    ]);

    const empty = await colourLines("", "typescript", "light");
    expect(empty).toEqual([[]]);
  });

  it("colours a line whole however long a busy computer takes over it", async () => {
    busyComputer(600);
    const text = "const busy = 42;\nreturn busy;";
    const [first, second] = await colourLines(text, "ts");

    const words = first?.map((run) => run.text.trim()).filter(Boolean);
    expect(words).toEqual(["const", "busy", "=", "42", ";"]);
    expect(colourOf(first, "const")).toBe(REPO_LIGHT_KEYWORD);
    expect(colourOf(first, "42")).not.toBe(REPO_LIGHT_KEYWORD);
    expect(colourOf(second, "return")).toBe(REPO_LIGHT_KEYWORD);
    expect(peekColourLines(text, "ts")).toBeDefined();
  }, 15_000);

  it("stops colouring a very long line at its time limit, leaves the rest plain and keeps none of it", async () => {
    const line = "const wide = [1, 2, 3].map((n) => n * 2);".repeat(500);
    const text = `${line}\nconst after = 1;`;
    const clock = busyComputer(1);
    const [long, after] = await colourLines(text, "ts");

    expect(clock.mock.calls.length).toBeLessThan(600);
    expect(textOf(long)).toBe(line);
    expect(colourOf(long, "const")).toBe(REPO_LIGHT_KEYWORD);
    const rest = long?.at(-1);
    expect(rest?.text.length).toBeGreaterThan(line.length / 2);
    expect(rest).toEqual({ text: rest?.text ?? "", italic: false, bold: false });
    expect(colourOf(after, "const")).toBe(REPO_LIGHT_KEYWORD);
    expect(peekColourLines(text, "ts")).toBeUndefined();
  }, 15_000);

  it("colours a long line whole the next time, once the computer that cut it short is free", async () => {
    const text = "const roomy = [1, 2, 3].map((n) => n * 2);".repeat(20);
    const clock = busyComputer(600);
    const [cut] = await colourLines(text, "ts");
    expect(cut?.at(-1)?.color).toBeUndefined();
    clock.mockRestore();

    const [whole] = await colourLines(text, "ts");
    expect(textOf(whole)).toBe(text);
    expect(whole?.every((run) => Boolean(run.color))).toBe(true);
    expect(whole?.filter((run) => run.text === "const")).toHaveLength(20);
    expect(peekColourLines(text, "ts")).toBeDefined();
  }, 15_000);
});

describe("MarkdownCodeBlock", () => {
  it("renders the header label, frame-1 text, and upgrades to Shiki token spans", async () => {
    const { container } = render(
      <MarkdownCodeBlock>
        <code className="language-ts">{"const answer = 42;\nreturn answer;\n"}</code>
      </MarkdownCodeBlock>,
    );

    expect(container.querySelector(".markdown-code")).not.toBeNull();
    expect(container.querySelector(".markdown-code-bar")).not.toBeNull();
    expect(container.querySelector(".markdown-code-lang")?.textContent).toBe("typescript");

    const pre = container.querySelector("pre");
    expect(pre?.textContent).toBe("const answer = 42;\nreturn answer;\n");

    await waitFor(() => {
      const keyword = screen.getByText("const");
      expect(keyword.tagName).toBe("SPAN");
      expect(keyword).toHaveStyle({ color: REPO_LIGHT_KEYWORD });
    });

    expect(pre?.textContent).toBe("const answer = 42;\nreturn answer;\n");
  }, 15_000);

  it("labels unlabeled code blocks as 'code' and handles empty/streaming content gracefully", () => {
    const { container, rerender } = render(
      <MarkdownCodeBlock>
        <code>{"plain text\n"}</code>
      </MarkdownCodeBlock>,
    );

    expect(container.querySelector(".markdown-code-lang")?.textContent).toBe("code");
    expect(container.querySelector("pre")?.textContent).toBe("plain text\n");

    rerender(<MarkdownCodeBlock>{undefined}</MarkdownCodeBlock>);
    expect(container.querySelector(".markdown-code-lang")?.textContent).toBe("code");
    expect(container.querySelector("pre")?.textContent).toBe("");

    rerender(
      <MarkdownCodeBlock>
        <code className="language-py">{""}</code>
      </MarkdownCodeBlock>,
    );
    expect(container.querySelector(".markdown-code-lang")?.textContent).toBe("python");
    expect(container.querySelector("pre")?.textContent).toBe("");
  });

  it("updates syntax highlight palette when the resolved theme switches between light and dark", async () => {
    setTheme("light");
    render(
      <MarkdownCodeBlock>
        <code className="language-ts">{"const greeting = 'hi';\n"}</code>
      </MarkdownCodeBlock>,
    );

    await waitFor(() => {
      expect(screen.getByText("const")).toHaveStyle({ color: REPO_LIGHT_KEYWORD });
    });

    act(() => {
      setTheme("dark");
    });

    await waitFor(() => {
      expect(screen.getByText("const")).toHaveStyle({ color: REPO_DARK_KEYWORD });
    });
  }, 15_000);

  it("copies code text and resets Copied feedback after 1800ms", async () => {
    const writeText = vi.fn().mockResolvedValue(undefined);
    Object.defineProperty(navigator, "clipboard", {
      value: { writeText },
      configurable: true,
    });

    render(
      <MarkdownCodeBlock>
        <code className="language-ts">{"const answer = 42;\n"}</code>
      </MarkdownCodeBlock>,
    );

    await screen.findByText("const");
    vi.useFakeTimers();

    const copyBtn = screen.getByRole("button", { name: "Copy code block" });
    expect(copyBtn).toHaveTextContent("Copy");
    expect(copyBtn).not.toHaveAttribute("data-copied");

    await act(async () => {
      fireEvent.click(copyBtn);
      await Promise.resolve();
    });

    expect(writeText).toHaveBeenCalledWith("const answer = 42;\n");
    expect(copyBtn).toHaveAttribute("aria-label", "Copied code block");
    expect(copyBtn).toHaveAttribute("data-copied", "true");
    expect(copyBtn).toHaveTextContent("Copied");

    act(() => {
      vi.advanceTimersByTime(1799);
    });
    expect(copyBtn).toHaveTextContent("Copied");

    act(() => {
      vi.advanceTimersByTime(1);
    });
    expect(copyBtn).toHaveTextContent("Copy");
    expect(copyBtn).toHaveAttribute("aria-label", "Copy code block");
    expect(copyBtn).not.toHaveAttribute("data-copied");
  }, 15_000);

  it("toggles Wrap lines and Unwrap lines with aria-pressed and wrapping classes on pre", () => {
    const { container } = render(
      <MarkdownCodeBlock>
        <code className="language-ts">{"const longLine = 'a'.repeat(200);\n"}</code>
      </MarkdownCodeBlock>,
    );

    const pre = container.querySelector("pre");
    const wrapBtn = screen.getByRole("button", { name: "Wrap lines" });
    expect(wrapBtn).toHaveTextContent("Wrap lines");
    expect(wrapBtn).toHaveAttribute("aria-pressed", "false");
    expect(pre).toHaveClass("whitespace-pre", "overflow-x-auto");
    expect(pre).not.toHaveClass("whitespace-pre-wrap");

    fireEvent.click(wrapBtn);
    expect(wrapBtn).toHaveTextContent("Unwrap lines");
    expect(wrapBtn).toHaveAttribute("aria-label", "Unwrap lines");
    expect(wrapBtn).toHaveAttribute("aria-pressed", "true");
    expect(pre).toHaveClass("whitespace-pre-wrap", "break-words");
    expect(pre).not.toHaveClass("overflow-x-auto");

    fireEvent.click(wrapBtn);
    expect(wrapBtn).toHaveTextContent("Wrap lines");
    expect(wrapBtn).toHaveAttribute("aria-pressed", "false");
    expect(pre).toHaveClass("whitespace-pre", "overflow-x-auto");
  });

  it("keeps active aria-pressed toggle buttons legible in dark mode at rest and on hover", () => {
    const markdownCss = readFileSync(
      resolve(
        dirname(fileURLToPath(import.meta.url)),
        "../../src/renderer/components/markdown.css",
      ),
      "utf8",
    );
    const unwrapped = markdownCss.replace(/@layer\s+components\s*\{([\s\S]*)\}\s*$/, "$1");
    const style = document.createElement("style");
    style.textContent = unwrapped;
    document.head.append(style);

    try {
      act(() => {
        setTheme("dark");
      });
      render(
        <MarkdownCodeBlock>
          <code className="language-ts">{"const x = 1;\n"}</code>
        </MarkdownCodeBlock>,
      );

      const wrapBtn = screen.getByRole("button", { name: "Wrap lines" });
      fireEvent.click(wrapBtn);
      expect(wrapBtn).toHaveAttribute("aria-pressed", "true");

      // Specificity (b = classes/attributes/pseudo-classes, c = elements) + source order for rules
      // in markdown.css, optionally simulating :hover or :focus-visible on the target button.
      const specificityOf = (selector: string): [number, number] => {
        const classesAttrsPseudos = (
          selector.match(/\.[a-zA-Z0-9_-]+|\[[^\]]+\]|:(?!not\(|is\()[a-zA-Z0-9_-]+/g) ?? []
        ).length;
        const elements = (selector.match(/(?:^|[\s>+~])[a-zA-Z][a-zA-Z0-9-]*/g) ?? []).length;
        return [classesAttrsPseudos, elements];
      };

      const resolvedProp = (
        el: Element,
        prop: "background" | "color",
        pseudo?: ":hover" | ":focus-visible",
      ): string => {
        let bestSpec: [number, number] = [-1, -1];
        let bestOrder = -1;
        let winner = "";
        let order = 0;
        const rules = style.sheet?.cssRules ?? [];
        for (const rule of rules) {
          if (!(rule instanceof CSSStyleRule)) continue;
          const value = rule.style.getPropertyValue(prop).trim();
          if (!value) continue;
          for (const rawSelector of rule.selectorText.split(",")) {
            const selector = rawSelector.trim();
            if (!selector) continue;
            order += 1;
            const hasHover = selector.includes(":hover");
            const hasFocus = selector.includes(":focus-visible");
            if (hasHover && pseudo !== ":hover") continue;
            if (hasFocus && pseudo !== ":focus-visible") continue;
            const probe = pseudo ? selector.replaceAll(pseudo, "") : selector;
            let matched: boolean;
            try {
              matched = el.matches(probe);
            } catch {
              matched = false;
            }
            if (!matched) continue;
            const spec = specificityOf(selector);
            const wins =
              spec[0] > bestSpec[0] ||
              (spec[0] === bestSpec[0] && spec[1] > bestSpec[1]) ||
              (spec[0] === bestSpec[0] && spec[1] === bestSpec[1] && order > bestOrder);
            if (wins) {
              bestSpec = spec;
              bestOrder = order;
              winner = value;
            }
          }
        }
        return winner;
      };

      expect(resolvedProp(wrapBtn, "background")).toBe("var(--color-ink)");
      expect(resolvedProp(wrapBtn, "color")).toBe("var(--color-paper-2)");
      expect(resolvedProp(wrapBtn, "background", ":hover")).toBe("var(--color-ink)");
      expect(resolvedProp(wrapBtn, "color", ":hover")).toBe("var(--color-paper-2)");
      expect(resolvedProp(wrapBtn, "background", ":focus-visible")).toBe("var(--color-ink)");
      expect(resolvedProp(wrapBtn, "color", ":focus-visible")).toBe("var(--color-paper-2)");
    } finally {
      style.remove();
    }
  });
});
