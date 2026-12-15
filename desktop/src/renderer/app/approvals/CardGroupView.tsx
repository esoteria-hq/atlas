// A card group: the waiting cards the engine says are one kind of action,
// in one account, from one chat or piece of work, as one card.
// Each card is a line, opened in place to read or
// decide it on its own; one press of Send all (or Allow all) or Dismiss all decides every card
// still waiting through `approval.decide_all`, which checks each as any yes is.
import { use, useEffect, useRef, useState } from "react";
import { groupKeys, groupTitle, MOST_IN_A_PRESS } from "../../api/card-groups";
import { useEngine } from "../../api/engine-context";
import { groupWorth, worthOf } from "../../api/worth";
import {
  CardFoot,
  CardFrame,
  CardHead,
  CardHeading,
  CardMainKey,
  CardProblem,
  CardStatePill,
  CardSub,
} from "../../components/card-frame";
import { Button } from "../../components/ui/button";
import { Icon } from "../../components/icon";
import { useUndoWait } from "../../store/use-undo-wait";
import { ApprovalsContext } from "../../store/approvals";
import { draftSubmission } from "../../store/card-drafts";
import { askWhy } from "../../store/dismiss-reasons";
import { ReasonPlaceContext } from "../cards/DismissReasons";
import type { CardPart } from "../../store/chat";
import { aim, lightGroup, pressUndoMs, UNDO_SEND_KINDS } from "../../store/voice";
import { UndoBar } from "../../components/say";
import { ApprovalCardView } from "./ApprovalCardView";
import { BatchDraftStepper, partDetail, partHeading } from "./BatchDraftStepper";
import { useCardState } from "./CardActionState";
import { CategoryTag, type CategoryOf, pillWorth, sameChip } from "./CategoryTag";
import { ICON, sourceOf } from "./card-view-parts";
import { FoldLayer } from "../../components/open-layer";

type GroupView =
  { mode: "list"; open: string | null } | { mode: "stepper"; initialId: string | null };

function editedLine(parts: readonly CardPart[]): string | null {
  const edited = parts.find(
    ({ card }) => draftSubmission({ id: card.id, revision: card.content_revision ?? 1 }).snapshot,
  );
  return edited ? `Finish your edits to “${partHeading(edited)}” first, then press its key.` : null;
}

const SAVED_VIEWS = new WeakMap<object, Map<string, GroupView>>();

function savedViewFor(engine: object, key: string): GroupView {
  return SAVED_VIEWS.get(engine)?.get(key) ?? { mode: "list", open: null };
}

function saveViewFor(engine: object, key: string, next: GroupView): void {
  let map = SAVED_VIEWS.get(engine);
  if (!map) {
    map = new Map();
    SAVED_VIEWS.set(engine, map);
  }
  if (next.mode === "list" && next.open === null) map.delete(key);
  else map.set(key, next);
}

export function CardGroupView({
  parts,
  lit = false,
}: {
  parts: readonly CardPart[];
  lit?: boolean;
}) {
  const engine = useEngine();
  const approvals = use(ApprovalsContext);
  const place = use(ReasonPlaceContext);
  const groupKey = parts[0]?.card.group ?? parts[0]?.card.id ?? "";
  const [view, setViewState] = useState<GroupView>(() => savedViewFor(engine, groupKey));
  const setView = (next: GroupView) => {
    saveViewFor(engine, groupKey, next);
    setViewState(next);
  };
  const [pressing, setPressing] = useState(false);
  const undoWait = useUndoWait();
  const [problem, setProblem] = useState<string | null>(null);
  const letterShown = view.mode === "stepper" || view.open !== null;
  const shines = lit && !letterShown && parts.length > 0;
  useEffect(() => (shines ? lightGroup() : undefined), [shines]);
  const [first] = parts;
  if (!first) return null;
  const lead = first.card;
  const waiting = parts.filter((part) => part.card.status === "pending" && !part.deciding);
  const pressed = waiting.slice(0, MOST_IN_A_PRESS);
  const title = groupTitle(parts);
  const keys = groupKeys(lead, pressed.length);
  const head = sourceOf(lead);
  const abouts = [
    ...new Set(parts.map((part) => (part.card.about ? JSON.stringify(part.card.about) : ""))),
  ].filter(Boolean);
  const crossWake = abouts.length > 1;
  const from = crossWake ? null : lead.about ? { about: lead.about } : null;
  const headMoney: CategoryOf = {
    worth: groupWorth(parts.map((part) => part.card)),
    category: lead.category,
  };
  const commitDecideAll = (decision: "approve" | "dismiss", target: readonly CardPart[]) => {
    setPressing(true);
    engine
      .request("approval.decide_all", {
        cards: target.map((part) => ({
          approval_id: part.card.id,
          ...(part.card.content_revision !== undefined
            ? { expected_revision: part.card.content_revision }
            : {}),
        })),
        decision,
        decision_id: crypto.randomUUID(),
      })
      .then(
        ({ cards, left }) => {
          approvals?.apply(cards);
          const own = cards.filter((card) => card.status === "dismissed" && card.own_work);
          if (decision === "dismiss" && place && own.length)
            askWhy({ card: "approval", ids: own.map((card) => card.id), heading: title, place });
          if (left.length)
            setProblem(
              `${left.length} of them ${left.length === 1 ? "is" : "are"} still waiting: ${left[0]?.problem ?? ""}`,
            );
        },
        (error: unknown) => setProblem(error instanceof Error ? error.message : String(error)),
      )
      .finally(() => setPressing(false));
  };
  const decideAll = (decision: "approve" | "dismiss") => {
    const held = decision === "approve" ? editedLine(pressed) : null;
    setProblem(held);
    if (held) return;
    const waitMs = decision === "approve" && UNDO_SEND_KINDS.has(lead.kind) ? pressUndoMs() : 0;
    const snapshot = [...pressed];
    undoWait.start({
      count: snapshot.length,
      label: keys.yes,
      waitMs,
      commit: () => commitDecideAll(decision, snapshot),
    });
  };
  const openLine = (id: string) => {
    setView({ mode: "list", open: id });
    aim(id);
  };
  const toggle = (id: string) => {
    const closing = view.mode === "list" && view.open === id;
    setView({ mode: "list", open: closing ? null : id });
    if (!closing) aim(id);
  };
  const toggleMode = () => {
    if (view.mode === "stepper") setView({ mode: "list", open: null });
    else setView({ mode: "stepper", initialId: view.open });
  };
  return (
    <CardFrame label={title} book={headMoney.worth?.book ?? null} lit={shines} presses={false}>
      <div className="flex flex-col gap-1.5">
        <header className="flex flex-col gap-0.5">
          <CardHead
            icon={ICON[lead.kind]}
            {...(head.source !== undefined ? { source: head.source } : {})}
            kind={head.kind}
            from={from}
            // A chat's cards carry no tag; Needs you's carry theirs.
            tag={lead.place === "chat" ? undefined : <CategoryTag {...headMoney} />}
          />
          <div className="flex items-center justify-between gap-2">
            <CardHeading>{title}</CardHeading>
            {parts.length > 1 && (
              <Button type="button" size="sm" variant="ghost" onClick={toggleMode}>
                <Icon name={view.mode === "stepper" ? "list" : "layers"} size="xs" />
                {view.mode === "stepper" ? "Show list" : "Step through"}
              </Button>
            )}
          </div>
          <CardSub>
            {crossWake ? `From ${abouts.length} wake-ups · ` : ""}In{" "}
            {lead.acts_from ?? lead.account}
          </CardSub>
        </header>
        {view.mode === "stepper" ? (
          <BatchDraftStepper
            parts={parts}
            headMoney={headMoney}
            initialId={view.initialId}
            onActiveChange={(id) =>
              saveViewFor(engine, groupKey, { mode: "stepper", initialId: id })
            }
          />
        ) : (
          <ul aria-label={title} className="m-0 flex list-none flex-col gap-2 p-0">
            {parts.map((part, index) => (
              <GroupLine
                key={part.card.id}
                part={part}
                index={index}
                total={parts.length}
                open={view.open === part.card.id}
                headMoney={headMoney}
                onToggle={() => toggle(part.card.id)}
                onStep={(nextIndex) => {
                  const next = parts[nextIndex];
                  if (next) openLine(next.card.id);
                }}
              />
            ))}
          </ul>
        )}
        {problem && <CardProblem>{problem}</CardProblem>}
        {undoWait.pending !== null ? (
          <UndoBar
            said={null}
            doing={`Sending ${undoWait.pending.count}`}
            at={undoWait.pending.at}
            wait={undoWait.pending.waitMs}
            onUndo={undoWait.cancel}
          />
        ) : (
          pressed.length > 1 && (
            <CardFoot>
              <Button
                size="sm"
                variant="ghost"
                disabled={pressing}
                onClick={() => decideAll("dismiss")}
              >
                {keys.no}
              </Button>
              <CardMainKey
                quiet={letterShown || !lit}
                disabled={pressing}
                onClick={() => decideAll("approve")}
              >
                {keys.yes}
              </CardMainKey>
            </CardFoot>
          )
        )}
      </div>
    </CardFrame>
  );
}

function GroupLine({
  part,
  index,
  total,
  open,
  headMoney,
  onToggle,
  onStep,
}: {
  part: CardPart;
  index: number;
  total: number;
  open: boolean;
  headMoney: CategoryOf;
  onToggle: () => void;
  onStep: (nextIndex: number) => void;
}) {
  const state = useCardState(part.card);
  const lineKey = useRef<HTMLButtonElement | null>(null);
  const title = partHeading(part);
  const detail = partDetail(part.card);
  const money: CategoryOf = {
    financial: part.card.financial,
    worth: worthOf(part.card),
    category: part.card.category,
  };
  const chip = open && part.card.place !== "chat" && !sameChip(money, headMoney);
  return (
    <li
      data-letter=""
      className="flex flex-col gap-1.5 border-t border-hair-2 pt-1.5 first:border-t-0 first:pt-0"
    >
      <button
        ref={lineKey}
        type="button"
        aria-expanded={open}
        onClick={onToggle}
        className="flex min-w-0 items-center gap-2 text-left text-body leading-5 text-ink hover:text-ink-2"
      >
        <span className="min-w-0 flex-1 truncate">
          {title}
          {detail && !title.includes(detail) && <span className="text-ink-3"> · {detail}</span>}
        </span>
        {state ? (
          <CardStatePill state={state} worth={chip ? pillWorth(money) : null} />
        ) : (
          chip && <CategoryTag {...money} />
        )}
        <Icon
          name="down"
          size="s"
          className={`flex-none text-ink-3 transition-transform motion-reduce:transition-none ${open ? "rotate-180" : ""}`}
        />
        <span className="sr-only">{open ? "Close" : "Open"}</span>
      </button>
      {open && <FoldLayer onClose={onToggle} back={lineKey} />}
      {open && <ApprovalCardView part={part} compact letter />}
      {open && total > 1 && (
        <div className="flex items-center justify-between gap-2 px-0.5 text-faint text-ink-3">
          <span className="tabular-nums">
            {index + 1} of {total}
          </span>
          <div className="flex items-center gap-1">
            <Button
              type="button"
              size="sm"
              variant="ghost"
              disabled={index === 0}
              onClick={() => onStep(index - 1)}
            >
              <Icon name="chevl" size="xs" />
              Previous
            </Button>
            <Button
              type="button"
              size="sm"
              variant="ghost"
              disabled={index === total - 1}
              onClick={() => onStep(index + 1)}
            >
              Next
              <Icon name="chev" size="xs" />
            </Button>
          </div>
        </div>
      )}
    </li>
  );
}
