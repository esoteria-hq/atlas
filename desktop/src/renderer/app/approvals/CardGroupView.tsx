// A card group (GLOSSARY: Card group): the waiting cards the engine says are one kind of action,
// in one account, from one chat or piece of work, as one card, Grok Bot's queued approvals
// stacked on one card with "Allow all {count}". Each card is a line, opened in place to read or
// decide it on its own; one press of Send all (or Allow all) or Dismiss all decides every card
// still waiting through `approval.decide_all`, which checks each as any yes is. Only a click:
// there is no spoken "approve all" (NeedsLine.tsx), so the group offers no words to say and
// stands for no card a spoken yes could land on; a line opened is its own card, lit as it opens.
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
import { draftSubmission } from "../../store/card-drafts";
import { askWhy } from "../../store/dismiss-reasons";
import { ReasonPlaceContext } from "../cards/DismissReasons";
import type { CardPart } from "../../store/chat";
import { aim, lightGroup } from "../../store/voice";
import { ApprovalCardView } from "./ApprovalCardView";
import { useCardState } from "./CardActionState";
import { CategoryTag, type CategoryOf, pillWorth, sameChip } from "./CategoryTag";
import { ICON, sourceOf } from "./card-view-parts";
import { FoldLayer } from "../../components/open-layer";

/** What the line says of a card: its heading, else its one line. */
const said = (part: CardPart) => part.card.heading || part.card.summary;

/** Why the press can't go yet: a line holding the user's unsent edits, which a press would send
 * without (as a single card's key waits for them: "Finish your edits first"). */
function editedLine(parts: readonly CardPart[]): string | null {
  const edited = parts.find((part) => draftSubmission({ id: part.card.id }).snapshot);
  return edited ? `Finish your edits to “${said(edited)}” first, then press its key.` : null;
}

export function CardGroupView({
  parts,
  lit = false,
}: {
  parts: readonly CardPart[];
  /** Opened on Needs you or Home, it wears the light as any opened card does (R83), and gives it
   * to a line opened inside it. */
  lit?: boolean;
}) {
  const engine = useEngine();
  const place = use(ReasonPlaceContext);
  const [open, setOpen] = useState<string | null>(null);
  const [pressing, setPressing] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  // Lit with no letter open, the group is the lit thing a spoken verb is said to: it takes none,
  // so the voice path refuses it (R205).
  const shines = lit && open === null && parts.length > 0;
  useEffect(() => (shines ? lightGroup() : undefined), [shines]);
  const [first] = parts;
  if (!first) return null;
  const lead = first.card;
  const waiting = parts.filter((part) => part.card.status === "pending" && !part.deciding);
  // One press decides at most what the engine takes in one; the rest wait for the next.
  const pressed = waiting.slice(0, MOST_IN_A_PRESS);
  const title = groupTitle(parts);
  const keys = groupKeys(lead, pressed.length);
  const head = sourceOf(lead);
  // The head's tag is the total of the figures its cards show, or none where they mix currencies,
  // books or cadences; an open letter's chip is drawn only where it differs (R190).
  const headMoney: CategoryOf = {
    worth: groupWorth(parts.map((part) => part.card)),
    category: lead.category,
  };
  const decideAll = (decision: "approve" | "dismiss") => {
    const held = decision === "approve" ? editedLine(pressed) : null;
    setProblem(held);
    if (held) return;
    setPressing(true);
    engine
      .request("approval.decide_all", {
        cards: pressed.map((part) => ({
          approval_id: part.card.id,
          expected_revision: part.card.content_revision,
        })),
        decision,
        decision_id: crypto.randomUUID(),
      })
      .then(
        ({ cards, left }) => {
          // Dismiss all on cards of Atlas's own work asks why once, in the group's place.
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
  const toggle = (id: string) => {
    setOpen(open === id ? null : id);
    // The line opened is what a spoken yes means now: the card the user is reading.
    if (open !== id) aim(id);
  };
  return (
    // Lit, it prints no words and Command-Return presses nothing: a group is sent by a click on
    // its Send all alone.
    <CardFrame label={title} book={headMoney.worth?.book ?? null} lit={shines} presses={false}>
      <div className="flex flex-col gap-1.5">
        <header className="flex flex-col gap-0.5">
          <CardHead
            icon={ICON[lead.kind]}
            source={head.source}
            kind={head.kind}
            from={lead.about ? { about: lead.about } : null}
            // A chat's cards carry no tag (GLOSSARY: Card category); Needs you's carry theirs.
            tag={lead.place === "chat" ? undefined : <CategoryTag {...headMoney} />}
          />
          <CardHeading>{title}</CardHeading>
          <CardSub>In {lead.acts_from ?? lead.account}</CardSub>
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
        {pressed.length > 1 && (
          <CardFoot>
            <Button
              size="sm"
              variant="ghost"
              disabled={pressing}
              onClick={() => decideAll("dismiss")}
            >
              {keys.no}
            </Button>
            {/* R148 (N4): with a letter open, the letter is the lit thing and its Send the one
                black key; Send all stays in its place, quiet, with the same words, width, Tab
                place and waits, and is black again once no letter is open. */}
            {/* R189: unlit (another waiting thing in the chat holds the light), Send all is quiet
                too, in the same place and width. */}
            <CardMainKey
              quiet={open !== null || !lit}
              disabled={pressing}
              onClick={() => decideAll("approve")}
            >
              {keys.yes}
            </CardMainKey>
          </CardFoot>
        )}
      </div>
    </CardFrame>
  );
}

/** One card of the group: its heading and how it stands, opened in place to read it whole and
 * decide it alone. */
function GroupLine({
  part,
  open,
  headMoney,
  onToggle,
}: {
  part: CardPart;
  open: boolean;
  /** What the group's head tag shows. */
  headMoney: CategoryOf;
  onToggle: () => void;
}) {
  const state = useCardState(part.card);
  const lineKey = useRef<HTMLButtonElement | null>(null);
  // What each email is, so Send all never sends words the user wasn't shown a line of.
  const subject = part.card.email?.subject;
  // R175: open, the letter's chip sits on its line, left of Close (a chat's cards carry none).
  // R190: only when it differs from the head's, so a figure is never printed twice; the same test
  // keeps the head's figure off the letter's state pill.
  const money: CategoryOf = {
    financial: part.card.financial,
    worth: worthOf(part.card),
    category: part.card.category,
  };
  const chip = open && part.card.place !== "chat" && !sameChip(money, headMoney);
  return (
    // A letter (R141 for letters): its Details brings this letter into view, not the group.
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
          {subject && <span className="text-ink-3"> · {subject}</span>}
        </span>
        {state ? (
          <CardStatePill state={state} worth={chip ? pillWorth(money) : null} />
        ) : (
          chip && <CategoryTag {...money} />
        )}
        <span className="flex-none text-meta text-ink-3">{open ? "Close" : "Open"}</span>
      </button>
      {/* R170 (H2): open, the letter is a layer, as Details and How? are. One Escape from anywhere
          in the group closes it, focus back on its line; the next closes the group to its row. A
          Details open inside it opens later, so it is higher and folds first. */}
      {open && <FoldLayer onClose={onToggle} back={lineKey} />}
      {open && <ApprovalCardView part={part} compact letter />}
    </li>
  );
}
