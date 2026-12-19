// Dual-MIME rich copy-paste (text/html + text/plain) and selection-aware copy.
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { createRef } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { AnswerKeys } from "../../src/renderer/app/session/AnswerKeys";
import { CopyKey } from "../../src/renderer/components/copy-key";
import {
  markdownToClipboardHtml,
  selectedRichContent,
  writeRichClipboard,
} from "../../src/renderer/lib/rich-copy";

class FakeClipboardItem {
  readonly items: Record<string, Blob>;
  constructor(items: Record<string, Blob>) {
    this.items = items;
  }
}

const originalClipboard = navigator.clipboard;
const originalClipboardItem = globalThis.ClipboardItem;
const originalAtlas = window.atlas;

afterEach(() => {
  window.getSelection()?.removeAllRanges();
  Object.defineProperty(navigator, "clipboard", {
    value: originalClipboard,
    configurable: true,
    writable: true,
  });
  Object.defineProperty(globalThis, "ClipboardItem", {
    value: originalClipboardItem,
    configurable: true,
    writable: true,
  });
  Object.defineProperty(window, "atlas", {
    value: originalAtlas,
    configurable: true,
    writable: true,
  });
});

function installDualClipboard() {
  const written: FakeClipboardItem[] = [];
  const write = vi.fn(async (items: FakeClipboardItem[]) => {
    written.push(...items);
  });
  const writeText = vi.fn(async () => undefined);
  Object.defineProperty(globalThis, "ClipboardItem", {
    value: FakeClipboardItem,
    configurable: true,
    writable: true,
  });
  Object.defineProperty(navigator, "clipboard", {
    value: { write, writeText },
    configurable: true,
    writable: true,
  });
  return { written, write, writeText };
}

describe("markdownToClipboardHtml", () => {
  it("converts headings h1 through h6 and paragraphs", () => {
    const md = ["# Title", "## Section", "###### Footnote", "", "First paragraph."].join("\n");
    const html = markdownToClipboardHtml(md);

    expect(html).toContain("<h1>Title</h1>");
    expect(html).toContain("<h2>Section</h2>");
    expect(html).toContain("<h6>Footnote</h6>");
    expect(html).toContain("<p>First paragraph.</p>");
  });

  it("formats bold, italic, strikethrough, and inline code", () => {
    const html = markdownToClipboardHtml(
      "Use **bold**, *italic*, ~~strike~~, and `const x = 1` here.",
    );

    expect(html).toBe(
      "<p>Use <strong>bold</strong>, <em>italic</em>, <del>strike</del>, and <code>const x = 1</code> here.</p>",
    );
  });

  it("does not italicize underscores inside identifiers or bare multiplication stars", () => {
    const html = markdownToClipboardHtml("Keep snake_case_name and 2 * 3 * 4 intact.");

    expect(html).toBe("<p>Keep snake_case_name and 2 * 3 * 4 intact.</p>");
  });

  it("renders safe http, https, and mailto links and strips unsafe schemes", () => {
    const md = [
      "[Docs](https://atlas.example.com/docs?a=1&b=2)",
      "[HTTP](http://example.com)",
      "[Mail](mailto:team@example.com)",
      "[Click](javascript:alert(1))",
      "[Data](data:text/html,<script>alert(1)</script>)",
    ].join(" ");
    const html = markdownToClipboardHtml(md);

    expect(html).toContain('<a href="https://atlas.example.com/docs?a=1&amp;b=2">Docs</a>');
    expect(html).toContain('<a href="http://example.com">HTTP</a>');
    expect(html).toContain('<a href="mailto:team@example.com">Mail</a>');
    expect(html).not.toContain("javascript:");
    expect(html).not.toContain("data:text/html");
    expect(html).toContain("Click");
    expect(html).toContain("Data");
  });

  it("escapes raw HTML tags, entities, and quotes to prevent XSS", () => {
    const md = '<script>alert("xss")</script> & <img src=x onerror=alert(1)>';
    const html = markdownToClipboardHtml(md);

    expect(html).not.toContain("<script>");
    expect(html).not.toContain("<img");
    expect(html).toBe(
      "<p>&lt;script&gt;alert(&quot;xss&quot;)&lt;/script&gt; &amp; &lt;img src=x onerror=alert(1)&gt;</p>",
    );
  });

  it("converts unordered and ordered lists", () => {
    const md = ["- **First** item", "- Second item", "", "1. Step one", "2. Step two"].join("\n");
    const html = markdownToClipboardHtml(md);

    expect(html).toContain("<ul><li><strong>First</strong> item</li><li>Second item</li></ul>");
    expect(html).toContain("<ol><li>Step one</li><li>Step two</li></ol>");
  });

  it("converts blockquotes", () => {
    const html = markdownToClipboardHtml("> Important **note**\n> second line");

    expect(html).toBe(
      "<blockquote><p>Important <strong>note</strong> second line</p></blockquote>",
    );
  });

  it("converts fenced code blocks without interpreting markdown or raw HTML inside", () => {
    const md = "```ts\nconst tag = '<script>**not bold**</script>';\n```";
    const html = markdownToClipboardHtml(md);

    expect(html).toBe(
      "<pre><code>const tag = '&lt;script&gt;**not bold**&lt;/script&gt;';</code></pre>",
    );
    expect(markdownToClipboardHtml("~~~\nplain **code**\n~~~")).toBe(
      "<pre><code>plain **code**</code></pre>",
    );
  });

  it("handles nested inline formatting and links with balanced parentheses", () => {
    const html = markdownToClipboardHtml(
      "See [**Atlas (docs)**](https://en.wikipedia.org/wiki/Atlas_(mythology)) and **bold *nested***.",
    );

    expect(html).toBe(
      '<p>See <a href="https://en.wikipedia.org/wiki/Atlas_(mythology)"><strong>Atlas (docs)</strong></a> and <strong>bold <em>nested</em></strong>.</p>',
    );
  });

  it("converts GFM pipe tables into semantic table markup", () => {
    const md = [
      "| Name | Status |",
      "| --- | :---: |",
      "| **Atlas** | `ready` |",
      "| Relay | [docs](https://example.com) |",
    ].join("\n");
    const html = markdownToClipboardHtml(md);

    expect(html).toContain("<table><thead><tr><th>Name</th><th>Status</th></tr></thead>");
    expect(html).toContain(
      '<tbody><tr><td><strong>Atlas</strong></td><td><code>ready</code></td></tr><tr><td>Relay</td><td><a href="https://example.com">docs</a></td></tr></tbody></table>',
    );
  });

  it("returns empty string for empty or whitespace-only input", () => {
    expect(markdownToClipboardHtml("")).toBe("");
    expect(markdownToClipboardHtml("   \n\n  ")).toBe("");
  });
});

describe("writeRichClipboard", () => {
  it("writes dual-MIME text/html and text/plain blobs via ClipboardItem", async () => {
    const { written, write, writeText } = installDualClipboard();

    const ok = await writeRichClipboard({
      text: "**Hello**",
      html: "<p><strong>Hello</strong></p>",
    });

    expect(ok).toBe(true);
    expect(write).toHaveBeenCalledTimes(1);
    expect(writeText).not.toHaveBeenCalled();
    expect(written).toHaveLength(1);
    const item = written[0];
    expect(item).toBeDefined();
    expect(await item?.items["text/html"]?.text()).toBe("<p><strong>Hello</strong></p>");
    expect(item?.items["text/html"]?.type).toBe("text/html");
    expect(await item?.items["text/plain"]?.text()).toBe("**Hello**");
    expect(item?.items["text/plain"]?.type).toBe("text/plain");
  });

  it("falls back to navigator.clipboard.writeText when ClipboardItem is unavailable", async () => {
    const writeText = vi.fn(async () => undefined);
    Object.defineProperty(globalThis, "ClipboardItem", {
      value: undefined,
      configurable: true,
      writable: true,
    });
    Object.defineProperty(navigator, "clipboard", {
      value: { writeText },
      configurable: true,
      writable: true,
    });

    const ok = await writeRichClipboard({ text: "Plain fallback", html: "<p>Plain fallback</p>" });

    expect(ok).toBe(true);
    expect(writeText).toHaveBeenCalledWith("Plain fallback");
  });

  it("falls back to writeText when navigator.clipboard.write rejects", async () => {
    const write = vi.fn(async () => {
      throw new Error("NotAllowedError");
    });
    const writeText = vi.fn(async () => undefined);
    Object.defineProperty(globalThis, "ClipboardItem", {
      value: FakeClipboardItem,
      configurable: true,
      writable: true,
    });
    Object.defineProperty(navigator, "clipboard", {
      value: { write, writeText },
      configurable: true,
      writable: true,
    });

    const ok = await writeRichClipboard({ text: "Recovered", html: "<p>Recovered</p>" });

    expect(ok).toBe(true);
    expect(write).toHaveBeenCalledTimes(1);
    expect(writeText).toHaveBeenCalledWith("Recovered");
  });

  it("falls back to window.atlas.clipboard.writeText when navigator.clipboard fails", async () => {
    const bridgeWrite = vi.fn(async () => true);
    Object.defineProperty(globalThis, "ClipboardItem", {
      value: undefined,
      configurable: true,
      writable: true,
    });
    Object.defineProperty(navigator, "clipboard", {
      value: {
        writeText: vi.fn(async () => {
          throw new Error("denied");
        }),
      },
      configurable: true,
      writable: true,
    });
    Object.defineProperty(window, "atlas", {
      value: { clipboard: { writeText: bridgeWrite } },
      configurable: true,
      writable: true,
    });

    const ok = await writeRichClipboard({ text: "Via bridge", html: "<p>Via bridge</p>" });

    expect(ok).toBe(true);
    expect(bridgeWrite).toHaveBeenCalledWith("Via bridge");
  });

  it("writes plain text only when html is omitted", async () => {
    const { write, writeText } = installDualClipboard();

    const ok = await writeRichClipboard({ text: "Only plain" });

    expect(ok).toBe(true);
    expect(write).not.toHaveBeenCalled();
    expect(writeText).toHaveBeenCalledWith("Only plain");
  });
});

describe("selectedRichContent", () => {
  it("returns selected text and HTML when selection lies inside the container", () => {
    const { container } = render(
      <div data-testid="reply">
        <p>
          Hello <strong>world</strong> today
        </p>
      </div>,
    );
    const reply = screen.getByTestId("reply");
    const paragraph = reply.querySelector("p");
    expect(paragraph).not.toBeNull();

    const range = document.createRange();
    range.selectNodeContents(paragraph as Node);
    const selection = window.getSelection();
    selection?.removeAllRanges();
    selection?.addRange(range);

    const selected = selectedRichContent(reply);
    expect(selected).not.toBeNull();
    expect(selected?.text).toBe("Hello world today");
    expect(selected?.html).toContain("<strong>world</strong>");
    expect(container).toBeTruthy();
  });

  it("strips button, .markdown-copy, script, and style chrome from selected content", () => {
    render(
      <div data-testid="reply">
        <div className="markdown-code">
          <button type="button" className="markdown-copy">
            Copy
          </button>
          <style>{".x { color: red; }"}</style>
          <pre>
            <code>const n = 42;</code>
          </pre>
        </div>
      </div>,
    );
    const reply = screen.getByTestId("reply");
    const range = document.createRange();
    range.selectNodeContents(reply);
    const selection = window.getSelection();
    selection?.removeAllRanges();
    selection?.addRange(range);

    const selected = selectedRichContent(reply);
    expect(selected).not.toBeNull();
    expect(selected?.html).not.toContain("<button");
    expect(selected?.html).not.toContain("markdown-copy");
    expect(selected?.html).not.toContain("<style");
    expect(selected?.html).toContain("<code>const n = 42;</code>");
    expect(selected?.text).not.toContain("Copy");
    expect(selected?.text).toContain("const n = 42;");
  });

  it("returns null when selection is collapsed or outside the container", () => {
    render(
      <div>
        <div data-testid="inside">
          <p>Inside text</p>
        </div>
        <div data-testid="outside">
          <p>Outside text</p>
        </div>
      </div>,
    );
    const inside = screen.getByTestId("inside");
    const outside = screen.getByTestId("outside");

    const outsideRange = document.createRange();
    outsideRange.selectNodeContents(outside);
    const selection = window.getSelection();
    selection?.removeAllRanges();
    selection?.addRange(outsideRange);
    expect(selectedRichContent(inside)).toBeNull();

    const collapsed = document.createRange();
    collapsed.setStart(inside, 0);
    collapsed.collapse(true);
    selection?.removeAllRanges();
    selection?.addRange(collapsed);
    expect(selectedRichContent(inside)).toBeNull();
    expect(selectedRichContent(null)).toBeNull();
  });
});

describe("CopyKey and AnswerKeys rich copy", () => {
  it("copies rich dual-MIME HTML + plain text and switches label to Copied", async () => {
    const user = userEvent.setup();
    const { written, write } = installDualClipboard();

    render(<CopyKey text={"# Heading\n\nSome **bold** text"} rich />);

    await user.click(screen.getByRole("button", { name: "Copy" }));

    expect(write).toHaveBeenCalledTimes(1);
    expect(await written[0]?.items["text/plain"]?.text()).toBe("# Heading\n\nSome **bold** text");
    expect(await written[0]?.items["text/html"]?.text()).toContain("<h1>Heading</h1>");
    expect(await written[0]?.items["text/html"]?.text()).toContain("<strong>bold</strong>");
    expect(await screen.findByRole("button", { name: "Copied" })).toBeInTheDocument();
  });

  it("copies plain text when rich is omitted", async () => {
    const user = userEvent.setup();
    const { write, writeText } = installDualClipboard();

    render(<CopyKey text="**plain**" />);

    await user.click(screen.getByRole("button", { name: "Copy" }));

    expect(write).not.toHaveBeenCalled();
    expect(writeText).toHaveBeenCalledWith("**plain**");
    expect(await screen.findByRole("button", { name: "Copied" })).toBeInTheDocument();
  });

  it("copies only the selected rich fragment inside containerRef when present", async () => {
    const user = userEvent.setup();
    const { written, write } = installDualClipboard();
    const containerRef = createRef<HTMLDivElement>();

    render(
      <div>
        <div ref={containerRef}>
          <p data-testid="lead">
            Selected <em>portion</em>
          </p>
          <p>Unselected tail</p>
        </div>
        <AnswerKeys
          text="Full **markdown** reply"
          newest
          rating={null}
          askAgain={null}
          containerRef={containerRef}
        />
      </div>,
    );

    const lead = screen.getByTestId("lead");
    const range = document.createRange();
    range.selectNodeContents(lead);
    const selection = window.getSelection();
    selection?.removeAllRanges();
    selection?.addRange(range);

    await user.click(screen.getByRole("button", { name: "Copy" }));

    expect(write).toHaveBeenCalledTimes(1);
    expect(await written[0]?.items["text/plain"]?.text()).toBe("Selected portion");
    expect(await written[0]?.items["text/html"]?.text()).toContain("<em>portion</em>");
    expect(await written[0]?.items["text/html"]?.text()).not.toContain("Unselected tail");
  });

  it("copies full markdown via AnswerKeys when no text is selected inside containerRef", async () => {
    const user = userEvent.setup();
    const { written, write } = installDualClipboard();
    const containerRef = createRef<HTMLDivElement>();

    render(
      <div>
        <div ref={containerRef}>
          <p>Rendered answer</p>
        </div>
        <AnswerKeys
          text="Full **markdown** reply"
          newest
          rating={null}
          askAgain={null}
          containerRef={containerRef}
        />
      </div>,
    );

    await user.click(screen.getByRole("button", { name: "Copy" }));

    expect(write).toHaveBeenCalledTimes(1);
    expect(await written[0]?.items["text/plain"]?.text()).toBe("Full **markdown** reply");
    expect(await written[0]?.items["text/html"]?.text()).toBe(
      "<p>Full <strong>markdown</strong> reply</p>",
    );
  });
});
