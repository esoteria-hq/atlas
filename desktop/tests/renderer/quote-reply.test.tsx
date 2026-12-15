// Pure formatter, parser, QuoteChip, and SelectionQuoteBar for Quote-Reply.
import { fireEvent, render, screen } from "@testing-library/react";
import { useRef } from "react";
import { describe, expect, it, vi } from "vitest";
import { QuoteChip } from "../../src/renderer/app/session/QuoteChip";
import { SelectionQuoteBar } from "../../src/renderer/app/session/SelectionQuoteBar";
import {
  formatQuotedSend,
  normalizeQuotedText,
  type QuotedReply,
  splitLeadingQuote,
} from "../../src/renderer/app/session/quote-reply";

describe("quote-reply formatter and parser", () => {
  it("normalizes whitespace, CRLF, consecutive newlines, and blank text", () => {
    expect(normalizeQuotedText("")).toBe("");
    expect(normalizeQuotedText("   \r\n\t \n  ")).toBe("");
    expect(normalizeQuotedText("  first line\r\n\r\n\r\nsecond line  ")).toBe(
      "first line\n\nsecond line",
    );
    expect(normalizeQuotedText("a\n\nb\n\n\n\nc\rd")).toBe("a\n\nb\n\nc\nd");
  });

  it("keeps 600 chars intact and truncates longer quotes gracefully", () => {
    const exact = "a".repeat(600);
    expect(normalizeQuotedText(exact)).toBe(exact);

    const words = `${"word ".repeat(119)}finalword beyond limit`;
    const truncated = normalizeQuotedText(words);
    expect(truncated.length).toBeLessThanOrEqual(600);
    expect(truncated.endsWith("…")).toBe(true);
    expect(truncated.endsWith("finalw…")).toBe(false);

    const unbroken = "x".repeat(700);
    const hardCut = normalizeQuotedText(unbroken);
    expect(hardCut.length).toBe(600);
    expect(hardCut.endsWith("…")).toBe(true);
  });

  it("formats single-line and multi-line quotes with trimmed body and rejects empty body", () => {
    const single: QuotedReply = { messageId: "m1", role: "atlas", text: "Check Q3 revenue" };
    expect(formatQuotedSend(single, "  Looks right  ")).toBe("> Check Q3 revenue\n\nLooks right");
    expect(formatQuotedSend(single, "   \n  ")).toBe("");

    const multi: QuotedReply = {
      messageId: "m2",
      role: "rep",
      text: "  Line one\r\nLine two\n\n\nLine three  ",
    };
    expect(formatQuotedSend(multi, "  Confirmed.\nNext step. ")).toBe(
      "> Line one\n> Line two\n>\n> Line three\n\nConfirmed.\nNext step.",
    );

    const blankQuote: QuotedReply = { messageId: "m3", role: "atlas", text: "   " };
    expect(formatQuotedSend(blankQuote, "  Just words  ")).toBe("Just words");
  });

  it("round-trips with splitLeadingQuote and preserves multiline body", () => {
    const cases: Array<{ quote: QuotedReply; body: string }> = [
      {
        quote: { messageId: "m1", role: "atlas", text: "Single line quote" },
        body: "Simple reply",
      },
      {
        quote: { messageId: "m2", role: "rep", text: "First line\nSecond line" },
        body: "Paragraph one\n\nParagraph two",
      },
      {
        quote: { messageId: "m3", role: "atlas", text: "Para A\n\nPara B" },
        body: "Reply line 1\nReply line 2",
      },
      {
        quote: { messageId: "m4", role: "atlas", text: "> nested quote\nouter" },
        body: "Following up",
      },
    ];

    for (const item of cases) {
      const sent = formatQuotedSend(item.quote, item.body);
      expect(splitLeadingQuote(sent)).toEqual({
        quote: item.quote.text,
        body: item.body,
      });
    }
  });

  it("leaves standalone blockquotes, plain text, and blank bodies unsplit", () => {
    const unchanged = [
      "",
      "Plain message without quotes",
      "> Standalone blockquote",
      "> Line 1\n> Line 2",
      "> Line 1\n\n   ",
      "> Line 1\nBody without blank separator",
      ">\n\nBody after empty quote",
    ];

    for (const text of unchanged) {
      expect(splitLeadingQuote(text)).toEqual({ quote: null, body: text });
    }
  });
});

describe("QuoteChip", () => {
  const sample: QuotedReply = {
    messageId: "msg-42",
    role: "atlas",
    text: "Revenue rose 14% across Q3 invoices.",
  };

  it("displays Quoting label, preview text with title, and removes on click", () => {
    const onRemove = vi.fn();
    render(<QuoteChip quote={sample} onRemove={onRemove} />);

    expect(screen.getByText("Quoting:")).toBeInTheDocument();
    const preview = screen.getByText(sample.text);
    expect(preview).toHaveAttribute("title", sample.text);
    expect(screen.queryByRole("button", { name: sample.text })).toBeNull();

    const removeBtn = screen.getByRole("button", { name: "Remove quote" });
    expect(removeBtn).toHaveAttribute("title", "Remove quote");
    fireEvent.click(removeBtn);
    expect(onRemove).toHaveBeenCalledTimes(1);
  });

  it("triggers onJump with messageId when preview is clicked", () => {
    const onJump = vi.fn();
    const onRemove = vi.fn();
    render(<QuoteChip quote={sample} onRemove={onRemove} onJump={onJump} />);

    const jumpBtn = screen.getByRole("button", { name: sample.text });
    fireEvent.click(jumpBtn);
    expect(onJump).toHaveBeenCalledWith("msg-42");
    expect(onRemove).not.toHaveBeenCalled();
  });
});

function selectRange(startNode: Node, startOffset: number, endNode: Node, endOffset: number) {
  const range = document.createRange();
  range.setStart(startNode, startOffset);
  range.setEnd(endNode, endOffset);
  const selection = window.getSelection();
  selection?.removeAllRanges();
  selection?.addRange(range);
  fireEvent(document, new Event("selectionchange"));
}

function selectTextOf(element: Element) {
  const walker = document.createTreeWalker(element, NodeFilter.SHOW_TEXT);
  const first = walker.nextNode();
  let last = first;
  let next = walker.nextNode();
  while (next) {
    last = next;
    next = walker.nextNode();
  }
  if (!first || !last) throw new Error("Expected text node inside element");
  selectRange(first, 0, last, (last.textContent ?? "").length);
}

function QuoteHarness({ onQuote }: { onQuote: (quote: QuotedReply) => void }) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  return (
    <div>
      <p data-testid="outside-text">Outside container words</p>
      <div ref={containerRef}>
        <p data-testid="non-message-text">Session header timestamp</p>
        <article data-role="atlas" data-message="m1">
          <p data-testid="atlas-text">{"  Revenue grew 18% year over year.  "}</p>
          <button type="button" data-testid="msg-button">
            Copy
          </button>
          <a href="https://example.com" data-testid="msg-link">
            Invoice link
          </a>
        </article>
        <article data-role="atlas" data-message="m2">
          <div data-message="atlas">
            <p data-testid="sent-msg-text">Sent message inner bubble text</p>
          </div>
        </article>
        <article data-role="rep" data-message="m3">
          <p data-testid="user-text">Please double check April totals.</p>
          <textarea data-testid="msg-textarea" defaultValue="Draft edit text" />
        </article>
        <div data-role="atlas">
          <div data-message="m4">
            <p data-testid="nested-msg-text">Nested message id text</p>
          </div>
        </div>
        <div data-testid="editable-box" contentEditable="true" suppressContentEditableWarning>
          Editable notes
        </div>
      </div>
      <SelectionQuoteBar containerRef={containerRef} onQuote={onQuote} />
    </div>
  );
}

describe("SelectionQuoteBar", () => {
  it("shows Add to chat for Atlas selection, quotes on click, and clears selection", () => {
    const onQuote = vi.fn();
    render(<QuoteHarness onQuote={onQuote} />);

    expect(screen.queryByRole("button", { name: /add to chat/i })).toBeNull();

    selectTextOf(screen.getByTestId("atlas-text"));
    const addButton = screen.getByRole("button", { name: /add to chat/i });
    expect(addButton).toBeInTheDocument();

    const downEvent = new MouseEvent("mousedown", { bubbles: true, cancelable: true });
    addButton.dispatchEvent(downEvent);
    expect(downEvent.defaultPrevented).toBe(true);

    fireEvent.click(addButton);
    expect(onQuote).toHaveBeenCalledWith({
      messageId: "m1",
      role: "atlas",
      text: "Revenue grew 18% year over year.",
    });
    expect(window.getSelection()?.toString() ?? "").toBe("");
    expect(screen.queryByRole("button", { name: /add to chat/i })).toBeNull();
  });

  it("captures user message quotes and resolves article id over styling marker", () => {
    const onQuote = vi.fn();
    render(<QuoteHarness onQuote={onQuote} />);

    selectTextOf(screen.getByTestId("user-text"));
    fireEvent.click(screen.getByRole("button", { name: /add to chat/i }));
    expect(onQuote).toHaveBeenLastCalledWith({
      messageId: "m3",
      role: "rep",
      text: "Please double check April totals.",
    });

    selectTextOf(screen.getByTestId("sent-msg-text"));
    fireEvent.click(screen.getByRole("button", { name: /add to chat/i }));
    expect(onQuote).toHaveBeenLastCalledWith({
      messageId: "m2",
      role: "atlas",
      text: "Sent message inner bubble text",
    });

    selectTextOf(screen.getByTestId("nested-msg-text"));
    fireEvent.click(screen.getByRole("button", { name: /add to chat/i }));
    expect(onQuote).toHaveBeenLastCalledWith({
      messageId: "m4",
      role: "atlas",
      text: "Nested message id text",
    });
  });

  it("captures quote and prevents default on Ctrl+L and Meta+L, ignoring Shift/Alt", () => {
    const onQuote = vi.fn();
    render(<QuoteHarness onQuote={onQuote} />);

    selectTextOf(screen.getByTestId("atlas-text"));

    const shiftKey = new KeyboardEvent("keydown", {
      key: "l",
      ctrlKey: true,
      shiftKey: true,
      bubbles: true,
      cancelable: true,
    });
    fireEvent(window, shiftKey);
    expect(shiftKey.defaultPrevented).toBe(false);
    expect(onQuote).not.toHaveBeenCalled();

    const altKey = new KeyboardEvent("keydown", {
      key: "l",
      metaKey: true,
      altKey: true,
      bubbles: true,
      cancelable: true,
    });
    fireEvent(window, altKey);
    expect(altKey.defaultPrevented).toBe(false);
    expect(onQuote).not.toHaveBeenCalled();

    const ctrlL = new KeyboardEvent("keydown", {
      key: "l",
      ctrlKey: true,
      bubbles: true,
      cancelable: true,
    });
    fireEvent(window, ctrlL);
    expect(ctrlL.defaultPrevented).toBe(true);
    expect(onQuote).toHaveBeenCalledTimes(1);
    expect(screen.queryByRole("button", { name: /add to chat/i })).toBeNull();

    selectTextOf(screen.getByTestId("user-text"));
    const metaL = new KeyboardEvent("keydown", {
      key: "L",
      metaKey: true,
      bubbles: true,
      cancelable: true,
    });
    fireEvent(window, metaL);
    expect(metaL.defaultPrevented).toBe(true);
    expect(onQuote).toHaveBeenCalledTimes(2);
    expect(onQuote).toHaveBeenLastCalledWith({
      messageId: "m3",
      role: "rep",
      text: "Please double check April totals.",
    });
  });

  it("ignores selections outside messages, across messages, or inside interactive controls", () => {
    const onQuote = vi.fn();
    render(<QuoteHarness onQuote={onQuote} />);

    const excludedTargets = [
      screen.getByTestId("outside-text"),
      screen.getByTestId("non-message-text"),
      screen.getByTestId("msg-button"),
      screen.getByTestId("msg-link"),
      screen.getByTestId("editable-box"),
    ];

    for (const target of excludedTargets) {
      selectTextOf(target);
      expect(screen.queryByRole("button", { name: /add to chat/i })).toBeNull();

      const key = new KeyboardEvent("keydown", {
        key: "l",
        ctrlKey: true,
        bubbles: true,
        cancelable: true,
      });
      fireEvent(window, key);
      expect(key.defaultPrevented).toBe(false);
      expect(onQuote).not.toHaveBeenCalled();
    }

    const textarea = screen.getByTestId("msg-textarea");
    const taRange = document.createRange();
    taRange.selectNode(textarea);
    window.getSelection()?.removeAllRanges();
    window.getSelection()?.addRange(taRange);
    fireEvent(document, new Event("selectionchange"));
    expect(screen.queryByRole("button", { name: /add to chat/i })).toBeNull();
    const taKey = new KeyboardEvent("keydown", {
      key: "l",
      metaKey: true,
      bubbles: true,
      cancelable: true,
    });
    fireEvent(window, taKey);
    expect(taKey.defaultPrevented).toBe(false);

    const atlasText = screen.getByTestId("atlas-text").firstChild;
    const userText = screen.getByTestId("user-text").firstChild;
    const outsideText = screen.getByTestId("outside-text").firstChild;
    if (!atlasText || !userText || !outsideText) throw new Error("Expected message text nodes");
    selectRange(atlasText, 0, userText, 6);
    expect(screen.queryByRole("button", { name: /add to chat/i })).toBeNull();

    selectRange(outsideText, 0, atlasText, 8);
    expect(screen.queryByRole("button", { name: /add to chat/i })).toBeNull();
  });

  it("responds to mouseup, keyup, collapsed selection, and anchors coordinates cleanly", () => {
    const onQuote = vi.fn();
    const prevDesc = Object.getOwnPropertyDescriptor(Range.prototype, "getBoundingClientRect");
    Object.defineProperty(Range.prototype, "getBoundingClientRect", {
      configurable: true,
      value: () => ({
        top: 120,
        bottom: 140,
        left: 200,
        right: 360,
        width: 160,
        height: 20,
        x: 200,
        y: 120,
        toJSON: () => ({}),
      }),
    });

    try {
      render(<QuoteHarness onQuote={onQuote} />);
      const textNode = screen.getByTestId("atlas-text").firstChild;
      if (!textNode) throw new Error("Expected text node");

      const range = document.createRange();
      range.setStart(textNode, 0);
      range.setEnd(textNode, (textNode.textContent ?? "").length);
      const selection = window.getSelection();
      selection?.removeAllRanges();
      selection?.addRange(range);
      fireEvent.mouseUp(document);

      const button = screen.getByRole("button", { name: /add to chat/i });
      expect(button.parentElement).toHaveStyle({ top: "78px", left: "280px" });

      selection?.removeAllRanges();
      fireEvent.keyUp(document);
      expect(screen.queryByRole("button", { name: /add to chat/i })).toBeNull();
    } finally {
      if (prevDesc) Object.defineProperty(Range.prototype, "getBoundingClientRect", prevDesc);
      else Reflect.deleteProperty(Range.prototype, "getBoundingClientRect");
    }
  });

  it("shows platform-appropriate keycap label when window.atlas platform is set", () => {
    const onQuote = vi.fn();
    vi.stubGlobal("atlas", { platform: "linux" });
    render(<QuoteHarness onQuote={onQuote} />);

    selectTextOf(screen.getByTestId("atlas-text"));
    expect(screen.getByText("Ctrl L")).toBeInTheDocument();
  });
});
