import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { MarkdownCodeBlock } from "../../src/renderer/components/markdown-code";
import { colourLines, normalizeCodeLanguage } from "../../src/renderer/lib/code-colours";
import { setTheme } from "../../src/renderer/store/theme";

const REPO_LIGHT_KEYWORD = "#CF222E";
const REPO_DARK_KEYWORD = "#FF7B72";

afterEach(() => {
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
});
