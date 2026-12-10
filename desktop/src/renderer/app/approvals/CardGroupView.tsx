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
import type { ApprovalCard } from "../../../contract/generated";
import { useTimer } from "../../lib/timers";
import { ApprovalsContext } from "../../store/approvals";
import { draftSubmission } from "../../store/card-drafts";
import { askWhy } from "../../store/dismiss-reasons";
import { ReasonPlaceContext } from "../cards/DismissReasons";
import type { CardPart } from "../../store/chat";
import { aim, lightGroup, pressUndoMs } from "../../store/voice";
import { ApprovalCardView } from "./ApprovalCardView";
import { useCardState } from "./CardActionState";
import { CategoryTag, type CategoryOf, pillWorth, sameChip } from "./CategoryTag";
import { ICON, sourceOf } from "./card-view-parts";
import { FoldLayer } from "../../components/open-layer";

const UNDO_SEND_KINDS = new Set(["email.send", "slack.send", "imessage.send", "browser.send"]);

const said = (part: CardPart) => part.card.heading || part.card.summary;

function editedLine(parts: readonly CardPart[]): string | null {
  const edited = parts.find(
    ({ card }) => draftSubmission({ id: card.id, revision: card.content_revision ?? 1 }).snapshot,
  );
  return edited ? `Finish your edits to “${said(edited)}” first, then press its key.` : null;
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
  const [open, setOpen] = useState<string | null>(null);
  const [pressing, setPressing] = useState(false);
  const [pendingUndo, setPendingUndo] = useState<number | null>(null);
  const undoTimer = useTimer();
  const [problem, setProblem] = useState<string | null>(null);
  const shines = lit && open === null && parts.length > 0;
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
  const cancelUndo = () => {
    undoTimer.cancel();
    setPendingUndo(null);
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
    if (waitMs > 0) {
      const snapshot = [...pressed];
      setPendingUndo(snapshot.length);
      undoTimer.start(waitMs, () => {
        setPendingUndo(null);
        commitDecideAll(decision, snapshot);
      });
      return;
    }
    commitDecideAll(decision, pressed);
  };
  const toggle = (id: string) => {
    setOpen(open === id ? null : id);
    if (open !== id) aim(id);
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
          <CardHeading>{title}</CardHeading>
          <CardSub>
            {crossWake ? `From ${abouts.length} wake-ups · ` : ""}In{" "}
            {lead.acts_from ?? lead.account}
          </CardSub>
        </header>
        <ul aria-label={title} className="m-0 flex list-none flex-col gap-2 p-0">
          {parts.map((part) => (
            <GroupLine
              key={part.card.id}
              part={part}
              open={open === part.card.id}
              headMoney={headMoney}
              onToggle={() => toggle(part.card.id)}
            />
          ))}
        </ul>
        {problem && <CardProblem>{problem}</CardProblem>}
        {pendingUndo !== null ? (
          <CardFoot>
            <span role="status" className="mr-auto text-meta text-ink-2">
              Sending {pendingUndo}…
            </span>
            <Button size="sm" variant="ghost" onClick={cancelUndo}>
              Undo
            </Button>
          </CardFoot>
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
                quiet={open !== null || !lit}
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

function lineDetail(card: ApprovalCard): string | undefined {
  const { body } = card;
  if (body.kind === "email.send") return body.email.subject || undefined;
  if (body.kind === "slack.send") return body.slack.destination.label || undefined;
  if (body.kind === "imessage.send") return body.text_message.to || undefined;
  if (body.kind === "calendar.change") return body.calendar.title || undefined;
  if (body.kind === "crm.change") return body.crm.record || undefined;
  return undefined;
}

function GroupLine({
  part,
  open,
  headMoney,
  onToggle,
}: {
  part: CardPart;
  open: boolean;
  headMoney: CategoryOf;
  onToggle: () => void;
}) {
  const state = useCardState(part.card);
  const lineKey = useRef<HTMLButtonElement | null>(null);
  const detail = lineDetail(part.card);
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
          {said(part)}
          {detail && !said(part).includes(detail) && (
            <span className="text-ink-3"> · {detail}</span>
          )}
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
    </li>
  );
}
