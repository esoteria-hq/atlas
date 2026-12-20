// The user's words in an ink bubble on the right (old Atlas `.you`).
import { prepare, type PreparedText } from "@chenglou/pretext";
import { Fragment, useLayoutEffect, useRef, type RefObject } from "react";
import { isPrivateLinkCandidate, useLinkTitles } from "../../api/link-titles";
import { fittedWidth } from "./bubble-fit";
import { splitBubbleLinks } from "../../lib/web-links";
import { splitLeadingQuote } from "./quote-reply";
import type { TeammateColorId } from "../teammates/TeammateAvatar";

export function Bubble({
  children,
  teammateColor,
}: {
  children: string;
  teammateColor?: TeammateColorId | undefined;
}) {
  const { quote, body } = splitLeadingQuote(children);
  const parts = splitBubbleLinks(quote !== null ? body : children);
  const candidates = parts
    .filter((part): part is Extract<typeof part, { kind: "link" }> => part.kind === "link")
    .map((part) => part.href)
    .filter(isPrivateLinkCandidate);
  const titles = useLinkTitles(candidates);
  const displayed = parts
    .map((part) => (part.kind === "link" ? (titles.get(part.href) ?? part.label) : part.text))
    .join("");
  const bubble = useFittedWidth(quote === null ? displayed : null);
  return (
    <div
      ref={bubble}
      data-teammate-bubble={teammateColor}
      className="min-w-0 cursor-text rounded-[16px_16px_6px_16px] bg-bubble-user px-3.5 py-2.5 text-body whitespace-pre-wrap text-bubble-user-ink shadow-[inset_0_0_0_1px_var(--color-bubble-user-edge)] [overflow-wrap:anywhere] selection:bg-bubble-user-ink selection:text-bubble-user"
    >
      {quote !== null && (
        <div
          data-quoted=""
          className="mb-1.5 line-clamp-3 border-l-2 border-current/45 pl-2.5 text-meta whitespace-pre-wrap text-current/80"
        >
          {quote}
        </div>
      )}
      {parts.map((part, index) =>
        part.kind === "link" ? (
          <a
            key={index}
            href={part.href}
            title={part.href}
            target="_blank"
            rel="noreferrer"
            className="cursor-pointer underline decoration-current/60 underline-offset-[3px] transition-colors hover:decoration-current"
          >
            {titles.get(part.href) ?? part.label}
          </a>
        ) : (
          <Fragment key={index}>{part.text}</Fragment>
        ),
      )}
    </div>
  );
}

/** Holds the bubble to its widest line, sized in the resize pass so no layout is forced. */
function useFittedWidth(text: string | null): RefObject<HTMLDivElement | null> {
  const bubble = useRef<HTMLDivElement>(null);
  useLayoutEffect(() => {
    const element = bubble.current;
    if (!element) return;
    if (text === null) {
      element.style.width = "";
      return;
    }
    const log = element.closest('[role="log"]') ?? document.documentElement;
    let measured: { font: string; prepared: PreparedText } | null = null;
    let logWidth: number | null = null;
    let live = true;

    const fit = (borderBox: { inlineSize: number; blockSize: number }) => {
      const style = getComputedStyle(element);
      const font = `${style.fontStyle} ${style.fontWeight} ${style.fontSize} ${style.fontFamily}`;
      const letterSpacing = Number.parseFloat(style.letterSpacing) || 0;
      if (!document.fonts.check(font, text)) {
        // Widths before the font loads are the fallback's; offset sizes ignore a scaled ancestor.
        void document.fonts.load(font, text).then(() => {
          if (live) fit({ inlineSize: element.offsetWidth, blockSize: element.offsetHeight });
        });
        return;
      }
      const key = `${font}|${letterSpacing}`;
      if (measured?.font !== key)
        measured = {
          font: key,
          prepared: prepare(text, font, { whiteSpace: "pre-wrap", letterSpacing }),
        };
      const padding = Number.parseFloat(style.paddingLeft) + Number.parseFloat(style.paddingRight);
      const paddingBlock =
        Number.parseFloat(style.paddingTop) + Number.parseFloat(style.paddingBottom);
      const content = fittedWidth(measured.prepared, {
        widthPx: borderBox.inlineSize - padding,
        heightPx: borderBox.blockSize - paddingBlock,
        lineHeightPx: Number.parseFloat(style.lineHeight),
      });
      element.style.width = content === null ? "" : `${content + padding}px`;
    };

    const observer = new ResizeObserver((entries) => {
      let size: ResizeObserverSize | null = null;
      for (const entry of entries) {
        if (entry.target === element) {
          size = entry.borderBoxSize[0] ?? null;
          continue;
        }
        const width = entry.contentRect.width;
        const resized = logWidth !== null && width !== logWidth;
        logWidth = width;
        if (resized && element.style.width) {
          element.style.width = "";
          return;
        }
      }
      if (size !== null) fit(size);
    });
    observer.observe(log);
    observer.observe(element);
    return () => {
      live = false;
      observer.disconnect();
      element.style.width = "";
    };
  }, [text]);
  return bubble;
}

export function ReactionPill({ emoji }: { emoji: string }) {
  return (
    <span
      role="img"
      aria-label={`Atlas reacted ${emoji}`}
      className="-mt-3 mr-2 rounded-full bg-paper-2 px-1.5 py-0.5 text-[0.8125rem] leading-none ring-2 ring-paper"
    >
      {emoji}
    </span>
  );
}
