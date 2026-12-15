// Signal-grounded email diff view: provenance chain, clickable signal chips, and optional
// generic-vs-grounded side-by-side comparison.
import { useState } from "react";
import type { EmailDraft, EmailSignalSpan } from "../../../contract/generated";
import { cn } from "../../lib/utils";
import { SignedOff } from "./email-words";

type TextSegment =
  | { kind: "text"; text: string }
  | { kind: "signal"; text: string; signalIndex: number; signal: EmailSignalSpan };

/** Safely splits text on case-insensitive literal matches of signal span_text without regex. */
function splitTextBySignals(text: string, signals: readonly EmailSignalSpan[]): TextSegment[] {
  if (!text) return [];
  const needles = signals
    .map((signal, signalIndex) => ({
      signal,
      signalIndex,
      needle: signal.span_text.toLowerCase(),
    }))
    .filter((entry) => entry.signal.span_text.trim().length > 0 && entry.needle.length > 0);

  if (needles.length === 0) return [{ kind: "text", text }];

  const lowerText = text.toLowerCase();
  const segments: TextSegment[] = [];
  let cursor = 0;

  while (cursor < text.length) {
    let bestIndex = -1;
    let bestEntry: (typeof needles)[number] | null = null;

    for (const entry of needles) {
      const found = lowerText.indexOf(entry.needle, cursor);
      if (found === -1) continue;
      if (
        bestIndex === -1 ||
        found < bestIndex ||
        (found === bestIndex && bestEntry !== null && entry.needle.length > bestEntry.needle.length)
      ) {
        bestIndex = found;
        bestEntry = entry;
      }
    }

    if (bestIndex === -1 || bestEntry === null) {
      segments.push({ kind: "text", text: text.slice(cursor) });
      break;
    }

    if (bestIndex > cursor) {
      segments.push({ kind: "text", text: text.slice(cursor, bestIndex) });
    }

    const end = Math.min(text.length, bestIndex + bestEntry.needle.length);
    if (end <= bestIndex) {
      segments.push({ kind: "text", text: text.slice(cursor) });
      break;
    }

    segments.push({
      kind: "signal",
      text: text.slice(bestIndex, end),
      signalIndex: bestEntry.signalIndex,
      signal: bestEntry.signal,
    });
    cursor = end;
  }

  return segments;
}

function HighlightedBody({
  body,
  signals,
  activeSignalIndex,
}: {
  body: string;
  signals: readonly EmailSignalSpan[];
  activeSignalIndex: number | null;
}) {
  const trimmed = body.replace(/^\n+|\n+$/g, "");
  const spansCrossParagraph = signals.some((signal) => /\n\s*\n/.test(signal.span_text));
  const paragraphs = spansCrossParagraph ? [trimmed] : trimmed.split(/\n\s*\n/);

  return (
    <>
      {paragraphs.map((paragraph, paragraphIndex) => (
        <p key={paragraphIndex} className="m-0 whitespace-pre-wrap [overflow-wrap:anywhere]">
          {splitTextBySignals(paragraph, signals).map((segment, segmentIndex) => {
            if (segment.kind === "text") {
              return <span key={segmentIndex}>{segment.text}</span>;
            }
            const isLit = activeSignalIndex === segment.signalIndex;
            const label = segment.signal.source_connector
              ? `${segment.signal.chip_label} (${segment.signal.source_connector})`
              : segment.signal.chip_label;
            return (
              <mark
                key={segmentIndex}
                data-signal-span=""
                data-signal-chip={segment.signal.chip_label}
                data-signal-lit={isLit ? "true" : undefined}
                title={label}
                className={cn(
                  "rounded-[4px] px-1 text-ink transition-colors",
                  isLit
                    ? "border border-grow bg-grow/30 font-medium"
                    : "border-b border-grow-line bg-grow-soft",
                )}
              >
                {segment.text}
              </mark>
            );
          })}
        </p>
      ))}
    </>
  );
}

export function SignalDiffView({ email }: { email: EmailDraft }) {
  const [activeSignalIndex, setActiveSignalIndex] = useState<number | null>(null);
  const context = email.signal_context;
  if (!context) return null;

  const provenance = (context.provenance_chain ?? []).filter((step) => step.trim().length > 0);
  const signals = (context.injected_signals ?? []).filter(
    (signal) => signal.chip_label.trim().length > 0 || signal.span_text.trim().length > 0,
  );
  const genericTemplate = context.generic_template?.trim() ?? "";
  const hasGeneric = genericTemplate.length > 0;
  const signature = email.signature ?? "";
  const footer = email.footer ?? "";

  const toggleSignal = (index: number) => {
    setActiveSignalIndex((current) => (current === index ? null : index));
  };

  return (
    <div data-signal-diff="" className="mt-1 flex flex-col gap-3">
      {provenance.length > 0 && (
        <ol
          aria-label="Provenance chain"
          data-signal-provenance=""
          className="m-0 flex list-none flex-wrap items-center gap-1.5 p-0"
        >
          {provenance.map((step, index) => (
            <li key={`${index}-${step}`} className="inline-flex items-center gap-1.5">
              {index > 0 && (
                <span aria-hidden="true" className="text-faint text-ink-3 select-none">
                  {"->"}
                </span>
              )}
              <span className="rounded-full bg-paper px-2.5 py-0.5 text-faint font-medium text-ink-2 shadow-(--shadow-line)">
                {step}
              </span>
            </li>
          ))}
        </ol>
      )}

      {signals.length > 0 && (
        <div
          role="group"
          aria-label="Signal sources"
          data-signal-chips=""
          className="flex flex-wrap items-center gap-1.5"
        >
          {signals.map((signal, index) => {
            const active = activeSignalIndex === index;
            return (
              <button
                key={`${index}-${signal.chip_label}`}
                type="button"
                data-raw="chip"
                aria-pressed={active}
                data-signal-chip-button=""
                onClick={() => toggleSignal(index)}
                className={cn(
                  "inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-faint transition-colors",
                  active
                    ? "border-grow bg-grow/25 font-medium text-ink shadow-(--shadow-line)"
                    : "border-grow-line bg-grow-soft text-ink hover:border-grow",
                )}
              >
                <span
                  aria-hidden="true"
                  className="inline-block size-[6px] flex-none rounded-full bg-grow"
                />
                <span>{signal.chip_label}</span>
                {signal.source_connector && (
                  <span className="text-ink-3">· {signal.source_connector}</span>
                )}
              </button>
            );
          })}
        </div>
      )}

      {hasGeneric ? (
        <div data-signal-comparison="" className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <section
            aria-label="Generic template"
            data-signal-generic=""
            className="flex min-w-0 flex-col gap-2 rounded-paper border border-hair-2 bg-paper p-3"
          >
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-hair-2 pb-2">
              <span className="text-faint font-medium text-ink-3">Generic template</span>
              <span className="rounded-full bg-paper-3 px-2 py-0.5 text-label font-medium text-ink-3">
                Skipped
              </span>
            </div>
            <div className="flex flex-col gap-2 text-body leading-[1.6] text-ink-3 line-through decoration-hair [overflow-wrap:anywhere]">
              {genericTemplate.split(/\n\s*\n/).map((paragraph, index) => (
                <p key={index} className="m-0 whitespace-pre-wrap">
                  {paragraph}
                </p>
              ))}
            </div>
          </section>

          <section
            aria-label="Signal-grounded draft"
            data-signal-grounded=""
            className="relative flex min-w-0 flex-col gap-2 overflow-hidden rounded-paper border border-grow-line bg-paper-2 p-3 pl-4 shadow-(--shadow-line)"
          >
            <span aria-hidden="true" className="absolute inset-y-0 left-0 w-[3px] bg-grow" />
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-hair-2 pb-2">
              <span className="inline-flex items-center gap-1.5 text-faint font-medium text-ink">
                <span
                  aria-hidden="true"
                  className="inline-block size-[7px] flex-none rounded-full bg-grow"
                />
                <span>Signal-grounded draft</span>
              </span>
              <span className="rounded-full border border-grow-line bg-grow-soft px-2 py-0.5 text-label font-medium text-ink-2">
                Verified sources
              </span>
            </div>
            <div className="flex flex-col gap-2.5 text-body leading-[1.6] text-ink-2 [overflow-wrap:anywhere]">
              <HighlightedBody
                body={email.body}
                signals={signals}
                activeSignalIndex={activeSignalIndex}
              />
              <SignedOff signature={signature} footer={footer} />
            </div>
          </section>
        </div>
      ) : (
        <section
          aria-label="Signal-grounded draft"
          data-signal-grounded=""
          className="relative flex min-w-0 flex-col gap-2.5 overflow-hidden rounded-paper border border-grow-line bg-paper-2 p-3 pl-4 text-body leading-[1.6] text-ink-2 shadow-(--shadow-line) [overflow-wrap:anywhere]"
        >
          <span aria-hidden="true" className="absolute inset-y-0 left-0 w-[3px] bg-grow" />
          <HighlightedBody
            body={email.body}
            signals={signals}
            activeSignalIndex={activeSignalIndex}
          />
          <SignedOff signature={signature} footer={footer} />
        </section>
      )}
    </div>
  );
}
