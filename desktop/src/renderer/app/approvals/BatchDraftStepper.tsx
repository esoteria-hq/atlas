// Paginated 1-of-N stepper for a card group: progress dots, Back/Next, arrow-key navigation,
// full inline ApprovalCardView editing/actions, and auto-advance to the next waiting draft.
import { type KeyboardEvent, useState } from "react";
import type { ApprovalCard } from "../../../contract/generated";
import { worthOf } from "../../api/worth";
import { CardStatePill } from "../../components/card-frame";
import { Icon } from "../../components/icon";
import { inField } from "../../components/open-layer";
import { Button } from "../../components/ui/button";
import { cn } from "../../lib/utils";
import type { CardPart } from "../../store/chat";
import { ApprovalCardView } from "./ApprovalCardView";
import { useCardState } from "./CardActionState";
import { CategoryTag, type CategoryOf, pillWorth, sameChip } from "./CategoryTag";

type StepDotState = "waiting" | "sent" | "dismissed";

export const partHeading = (part: CardPart): string => part.card.heading || part.card.summary;

export function partDetail(card: ApprovalCard): string | undefined {
  const { body } = card;
  if (body.kind === "email.send") return body.email.subject || undefined;
  if (body.kind === "slack.send") return body.slack.destination.label || undefined;
  if (body.kind === "imessage.send") return body.text_message.to || undefined;
  if (body.kind === "calendar.change") return body.calendar.title || undefined;
  if (body.kind === "crm.change") return body.crm.record || undefined;
  return undefined;
}

const isPending = (part: CardPart): boolean => part.card.status === "pending";

function dotStateOf(part: CardPart): StepDotState {
  if (part.card.status === "sent" || part.card.status === "sending") return "sent";
  if (part.card.status === "dismissed") return "dismissed";
  return "waiting";
}

function statusWordOf(part: CardPart): string {
  if (part.card.outcome?.state === "superseded") return "superseded";
  switch (part.card.status) {
    case "pending":
      return "waiting";
    case "sending":
      return "sending";
    case "sent":
      return "sent";
    case "dismissed":
      return "dismissed";
    case "failed":
      return "failed";
    case "unknown":
      return "unknown";
  }
}

function dotLook(state: StepDotState, active: boolean): string {
  if (active) return "size-2.5 bg-ink ring-2 ring-hair";
  if (state === "sent") return "size-2 bg-ink-2";
  if (state === "dismissed") return "size-2 bg-well";
  return "size-2 border border-ink-3 bg-paper-2";
}

function firstPendingId(parts: readonly CardPart[]): string {
  return (parts.find(isPending) ?? parts[0])?.card.id ?? "";
}

function nextPendingIndex(parts: readonly CardPart[], startIndex: number): number {
  const total = parts.length;
  for (let offset = 0; offset < total; offset++) {
    const index = (startIndex + offset) % total;
    const candidate = parts[index];
    if (candidate && isPending(candidate)) return index;
  }
  return -1;
}

function nextPendingId(parts: readonly CardPart[], afterIndex: number): string | null {
  const total = parts.length;
  for (let offset = 1; offset < total; offset++) {
    const candidate = parts[(afterIndex + offset) % total];
    if (candidate && isPending(candidate)) return candidate.card.id;
  }
  return null;
}

function resolveActiveIndex(
  parts: readonly CardPart[],
  activeId: string,
  fallbackIndex: number,
): number {
  const found = parts.findIndex((part) => part.card.id === activeId);
  if (found >= 0) return found;
  if (parts.length === 0) return 0;
  const clamped = Math.min(Math.max(0, fallbackIndex), parts.length - 1);
  const pending = nextPendingIndex(parts, clamped);
  return pending >= 0 ? pending : clamped;
}

function inEditable(target: EventTarget | null): boolean {
  if (inField(target)) return true;
  if (!(target instanceof Element)) return false;
  return (
    target.closest(
      "input, textarea, select, [role='textbox'], [contenteditable='true'], [contenteditable='']",
    ) !== null
  );
}

export function BatchDraftStepper({
  parts,
  headMoney,
  initialId,
  onActiveChange,
}: {
  parts: readonly CardPart[];
  headMoney: CategoryOf;
  initialId?: string | null;
  onActiveChange?: (id: string) => void;
}) {
  const [activeId, setActiveId] = useState<string>(() => initialId || firstPendingId(parts));
  const [seen, setSeen] = useState<{ id: string; index: number; pending: boolean }>(() => {
    const index = resolveActiveIndex(parts, activeId, 0);
    const current = parts[index];
    return {
      id: current?.card.id ?? "",
      index,
      pending: current ? isPending(current) : false,
    };
  });

  const resolvedIndex = resolveActiveIndex(parts, activeId, seen.index);
  const active = parts[resolvedIndex];
  const currentId = active?.card.id ?? "";
  const currentPending = active ? isPending(active) : false;

  if (
    active &&
    (seen.id !== currentId || seen.index !== resolvedIndex || seen.pending !== currentPending)
  ) {
    const transitioned = seen.id === currentId && seen.pending && !currentPending;
    const nextId = transitioned ? nextPendingId(parts, resolvedIndex) : null;
    if (nextId && nextId !== currentId) {
      const nextIndex = parts.findIndex((part) => part.card.id === nextId);
      setActiveId(nextId);
      onActiveChange?.(nextId);
      setSeen({ id: nextId, index: Math.max(nextIndex, 0), pending: true });
    } else {
      if (activeId !== currentId) {
        setActiveId(currentId);
        onActiveChange?.(currentId);
      }
      setSeen({ id: currentId, index: resolvedIndex, pending: currentPending });
    }
  }

  if (!active) return null;

  const selectIndex = (index: number) => {
    const next = parts[index];
    if (next) {
      setActiveId(next.card.id);
      onActiveChange?.(next.card.id);
    }
  };

  const handleKeyDown = (event: KeyboardEvent<HTMLDivElement>) => {
    if (
      event.altKey ||
      event.ctrlKey ||
      event.metaKey ||
      event.shiftKey ||
      event.nativeEvent.isComposing
    )
      return;
    if (inEditable(event.target)) return;
    if (event.key === "ArrowLeft" && resolvedIndex > 0) {
      event.preventDefault();
      selectIndex(resolvedIndex - 1);
    } else if (event.key === "ArrowRight" && resolvedIndex < parts.length - 1) {
      event.preventDefault();
      selectIndex(resolvedIndex + 1);
    }
  };

  return (
    <div className="flex flex-col gap-2" onKeyDown={handleKeyDown}>
      <nav
        aria-label="Draft batch navigation"
        className="flex flex-wrap items-center justify-between gap-2 rounded-inset bg-paper px-2.5 py-1.5"
      >
        <div className="flex flex-wrap items-center gap-1">
          {parts.map((part, index) => {
            const dotState = dotStateOf(part);
            const isActive = index === resolvedIndex;
            const label = `Draft ${index + 1} of ${parts.length}: ${partHeading(part)} (${statusWordOf(part)})`;
            return (
              <button
                key={part.card.id}
                type="button"
                data-raw="chip"
                data-step-state={dotState}
                aria-label={label}
                aria-current={isActive ? "step" : undefined}
                title={label}
                onClick={() => selectIndex(index)}
                className="flex h-5 w-5 items-center justify-center rounded-full focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-ink"
              >
                <span
                  aria-hidden="true"
                  className={cn(
                    "block rounded-full transition-transform motion-reduce:transition-none",
                    dotLook(dotState, isActive),
                  )}
                />
              </button>
            );
          })}
        </div>
        <div className="flex items-center gap-1.5">
          <Button
            type="button"
            size="sm"
            variant="quiet"
            disabled={resolvedIndex === 0}
            onClick={() => selectIndex(resolvedIndex - 1)}
          >
            <Icon name="chevl" size="xs" />
            Back
          </Button>
          <span
            aria-live="polite"
            aria-atomic="true"
            className="min-w-12 text-center text-faint font-medium text-ink-2 tabular-nums"
          >
            {resolvedIndex + 1} of {parts.length}
          </span>
          <Button
            type="button"
            size="sm"
            variant="quiet"
            disabled={resolvedIndex === parts.length - 1}
            onClick={() => selectIndex(resolvedIndex + 1)}
          >
            Next
            <Icon name="chev" size="xs" />
          </Button>
        </div>
      </nav>
      <ActiveDraftSummary part={active} headMoney={headMoney} />
      <ApprovalCardView key={active.card.id} part={active} compact letter aimOnShow />
    </div>
  );
}

function ActiveDraftSummary({ part, headMoney }: { part: CardPart; headMoney: CategoryOf }) {
  const state = useCardState(part.card);
  const title = partHeading(part);
  const detail = partDetail(part.card);
  const money: CategoryOf = {
    financial: part.card.financial,
    worth: worthOf(part.card),
    category: part.card.category,
  };
  const chip = part.card.place !== "chat" && !sameChip(money, headMoney);
  return (
    <div className="flex min-w-0 items-center gap-2 px-0.5 text-body leading-5 text-ink">
      <span className="min-w-0 flex-1 truncate font-medium">
        {title}
        {detail && !title.includes(detail) && (
          <span className="font-normal text-ink-3"> · {detail}</span>
        )}
      </span>
      {state ? (
        <CardStatePill state={state} worth={chip ? pillWorth(money) : null} />
      ) : (
        chip && <CategoryTag {...money} />
      )}
    </div>
  );
}
