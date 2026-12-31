// Floating Ink pill shown over a selected chat message ("Add to chat" + Cmd/Ctrl+L).
import type { RefObject } from "react";
import { Keycap } from "../../components/ui/keycap";
import { onPcKeyboard } from "../../lib/platform";
import { useCommandShortcut } from "../../lib/use-command-shortcut";
import { readContainedSelection, useTextSelection } from "../../lib/use-text-selection";
import { normalizeQuotedText, type QuotedReply } from "./quote-reply";

const EXCLUDED_SELECTOR =
  'input, textarea, select, [contenteditable="true"], [contenteditable=""], button, a';
const ROLE_SELECTOR = '[data-role="atlas"], [data-role="rep"]';

function nodeElement(node: Node): Element | null {
  return node instanceof Element ? node : node.parentElement;
}

function isExcludedNode(node: Node): boolean {
  const el = nodeElement(node);
  return el !== null && el.closest(EXCLUDED_SELECTOR) !== null;
}

function isExcludedRange(range: Range): boolean {
  if (isExcludedNode(range.startContainer) || isExcludedNode(range.endContainer)) return true;
  if (
    range.startContainer === range.endContainer &&
    range.startContainer.nodeType === Node.ELEMENT_NODE &&
    range.endOffset > range.startOffset
  ) {
    const children = [...range.startContainer.childNodes].slice(range.startOffset, range.endOffset);
    if (children.length > 0 && children.every(isExcludedNode)) return true;
  }
  return false;
}

function findMessageMeta(
  node: Node,
  container: HTMLElement,
): { messageId: string; role: "atlas" | "rep" } | null {
  const el = nodeElement(node);
  if (!el || !container.contains(el)) return null;
  const roleEl = el.closest<HTMLElement>(ROLE_SELECTOR);
  if (!roleEl || !container.contains(roleEl)) return null;
  const role = roleEl.dataset.role;
  if (role !== "atlas" && role !== "rep") return null;
  const ownId = roleEl.dataset.message;
  if (ownId) return { messageId: ownId, role };
  const msgEl = el.closest<HTMLElement>("[data-message]");
  if (!msgEl || !roleEl.contains(msgEl)) return null;
  const messageId = msgEl.dataset.message;
  return messageId ? { messageId, role } : null;
}

function readMessageQuote(range: Range, container: HTMLElement): QuotedReply | null {
  if (isExcludedRange(range)) return null;
  const text = normalizeQuotedText(range.toString());
  if (!text) return null;
  const startMeta = findMessageMeta(range.startContainer, container);
  const endMeta = findMessageMeta(range.endContainer, container);
  if (!startMeta || !endMeta) return null;
  if (startMeta.messageId !== endMeta.messageId || startMeta.role !== endMeta.role) return null;
  return { messageId: startMeta.messageId, role: startMeta.role, text };
}

const sameQuote = (a: QuotedReply, b: QuotedReply): boolean =>
  a.messageId === b.messageId && a.role === b.role && a.text === b.text;

const isPcPlatform = (): boolean =>
  typeof window !== "undefined" && Boolean(window.atlas?.platform) && onPcKeyboard();

export function SelectionQuoteBar({
  containerRef,
  onQuote,
}: {
  containerRef: RefObject<HTMLElement | null>;
  onQuote: (quote: QuotedReply) => void;
}) {
  const [picked, clearSelection] = useTextSelection(containerRef, readMessageQuote, sameQuote);

  const commitQuote = (quote: QuotedReply) => {
    onQuote(quote);
    clearSelection();
  };

  useCommandShortcut("l", () => {
    const live = readContainedSelection(containerRef.current, readMessageQuote);
    const quote = live?.data ?? null;
    if (!quote) return false;
    commitQuote(quote);
    return true;
  });

  if (!picked) return null;

  const { rect, data: quote } = picked;
  const top = rect.top < 52 ? rect.bottom + 8 : Math.max(8, rect.top - 42);
  const center = rect.left + rect.width / 2;
  const left =
    typeof window !== "undefined" && window.innerWidth > 176
      ? Math.max(88, Math.min(window.innerWidth - 88, center))
      : center;
  const pc = isPcPlatform();

  return (
    <div
      style={{ top, left, transform: "translateX(-50%)" }}
      className="pointer-events-none fixed z-50"
    >
      <button
        type="button"
        data-raw="chip"
        aria-keyshortcuts={pc ? "Control+L" : "Meta+L"}
        onMouseDown={(event) => event.preventDefault()}
        onClick={() => commitQuote(quote)}
        className="pointer-events-auto inline-flex cursor-pointer items-center gap-2 rounded-[10px] bg-ink px-3 py-1.5 text-meta font-medium whitespace-nowrap text-paper-2 shadow-(--shadow-pop)"
      >
        <span>Add to chat</span>
        <span aria-hidden="true" className="inline-flex">
          <Keycap>{pc ? "Ctrl L" : "⌘L"}</Keycap>
        </span>
      </button>
    </div>
  );
}
