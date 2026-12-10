// A result card carried into a chat: attached in the composer before sending, and shown above
// the user's message bubble once sent.
import { useState } from "react";
import type { AttachedCard, CardAbout, ExecutionCard } from "../../../contract/generated";
import { resultWords } from "../../api/executions";
import { aboutLine, aboutSaid } from "../../components/card-about";
import { CardYourMove } from "../../components/card-frame";
import { Icon, type IconName } from "../../components/icon";
import { Markdown } from "../../components/markdown";
import { withoutMedia } from "../../components/media-lines";
import { Orb } from "../../components/orb/Orb";
import { Button } from "../../components/ui/button";

export function attachedCardOf(work: ExecutionCard): AttachedCard {
  return {
    execution_id: work.id,
    title: work.title,
    ...(work.about !== undefined ? { about: work.about } : {}),
    summary: resultWords(work) ?? "",
    your_move: work.your_move ?? "",
  };
}

function cardSourceIcon(about?: CardAbout | null): IconName {
  const said = aboutSaid(about);
  const source = [said?.on, said?.routine].filter(Boolean).join(" ").toLowerCase();
  if (source.includes("mail") || source.includes("gmail") || source.includes("outlook"))
    return "mail";
  if (source.includes("slack") || source.includes("message")) return "chat";
  if (source.includes("calendar")) return "cal";
  if (about?.routine) return "repeat";
  return "doc";
}

function plainPreview(summary: string): string {
  return withoutMedia(summary)
    .replace(/\[([^\]]+)\]\([^)]+\)/g, "$1")
    .replace(/[*_`#>]/g, "")
    .replace(/\s+/g, " ")
    .trim();
}

export function AttachedCardInvite() {
  return (
    <section
      aria-label="Ask Atlas about this card"
      className="mx-auto flex w-full max-w-[580px] flex-col items-center gap-3.5 px-5 py-16 text-center"
    >
      <Orb size={48} state="idle" />
      <h2 className="m-0 font-display text-[22px] leading-7 text-ink">Ask Atlas about this</h2>
    </section>
  );
}

export function AttachedCardChip({
  card,
  onRemove,
}: {
  card: AttachedCard;
  onRemove?: (() => void) | undefined;
}) {
  const said = aboutSaid(card.about);
  const source = [said?.routine, said?.on].filter(Boolean).join(" · ");
  const preview = plainPreview(card.summary ?? "");
  const subline = [source, preview].filter(Boolean).join(" · ");
  return (
    <div className="mx-2.5 mt-2.5 flex items-start gap-2.5 rounded-[14px] bg-paper px-3 py-2 shadow-[inset_0_0_0_1px_var(--color-hair-2)]">
      <Icon name={cardSourceIcon(card.about)} size="s" className="mt-0.5 flex-none text-ink-3" />
      <div className="flex min-w-0 flex-1 flex-col gap-0.5">
        <span className="truncate text-row font-medium text-ink">{card.title}</span>
        {subline && <span className="line-clamp-2 text-faint leading-4 text-ink-3">{subline}</span>}
      </div>
      {onRemove && (
        <Button
          variant="plain"
          size="icon-sm"
          aria-label="Remove attached card"
          title="Remove attached card"
          onClick={onRemove}
          type="button"
        >
          <Icon name="x" size="s" />
        </Button>
      )}
    </div>
  );
}

const LONG_SUMMARY = 220;

export function SentCard({ card }: { card: AttachedCard }) {
  const [expanded, setExpanded] = useState(false);
  const summary = withoutMedia(card.summary ?? "").trim();
  const isLong = summary.length > LONG_SUMMARY || summary.includes("\n");
  const about = aboutLine(card.about);
  return (
    <div className="flex w-full max-w-[480px] flex-col gap-1.5 rounded-[14px] bg-paper-2 px-3.5 py-2.5 text-left shadow-[inset_0_0_0_1px_var(--color-hair-2)]">
      <div className="flex min-w-0 items-center gap-2">
        <Icon name={cardSourceIcon(card.about)} size="s" className="flex-none text-ink-3" />
        <span className="min-w-0 flex-1 truncate text-row font-medium text-ink">{card.title}</span>
      </div>
      {about && <div className="flex min-w-0 text-faint leading-4 text-ink-3">{about}</div>}
      {summary && (
        <div
          className={
            expanded || !isLong ? "text-meta text-ink-2" : "line-clamp-3 text-meta text-ink-2"
          }
        >
          <Markdown text={summary} />
        </div>
      )}
      {card.your_move && (expanded || !isLong) && <CardYourMove>{card.your_move}</CardYourMove>}
      {isLong && (
        <button
          type="button"
          onClick={() => setExpanded((was) => !was)}
          className="self-start text-faint font-medium text-ink-3 underline decoration-hair underline-offset-[3px] hover:text-ink"
        >
          {expanded ? "Show less" : "Show more"}
        </button>
      )}
    </div>
  );
}
