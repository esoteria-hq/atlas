// A waiting card changed in the rep's words (brand v5 ticket 05): "make it shorter" spoken over
// Atlas, the lit card's hint clicked, or a change typed into "Change it", goes to the engine
// (approval.revise), which rewrites the card's editable fields and keeps them as an edit, the card
// still waiting; never a send. The card says what was heard while Atlas works, then shows the new
// version (it arrives as approval.update) with Undo (approval.revise_undo). The user's unsent edits
// travel with the change, which is made over them; a newer version arriving over edits it wasn't
// made over asks which to keep (`NewVersion`).
import { answerOf } from "../../api";
import { use, useState } from "react";
import type { ApprovalCard, ApprovalEdits, ApprovalKind } from "../../../contract/generated";
import { EngineContext } from "../../api/engine-context";
import { reason } from "../../api";
import { Button } from "../../components/ui/button";

export interface Revision {
  /** The change, in the rep's words. */
  words: string;
  /** Said over Atlas, not clicked: the card says it heard it. */
  spoken: boolean;
  /** Atlas is still rewriting it. */
  working: boolean;
  /** Why Atlas couldn't change it, or undo the change, in the engine's words. */
  problem: string | null;
  appliedRevision?: number;
}

/** The change in words under way or made on card `cardId`; `revise` is null where no engine
 * serves the card (it can't be changed in words there). The user's unsent `edits`, when they have
 * some, travel with the change, which is made over them; `onRevised` hears the new version and
 * whether it was made over their edits. */
export function useRevision(
  cardId: string,
  contentRevision = 1,
  onRevised?: (card: ApprovalCard, overEdits: boolean) => void,
) {
  const engine = use(EngineContext);
  const [revision, setRevision] = useState<Revision | null>(null);
  const revise = (words: string, spoken: boolean, edits?: ApprovalEdits) => {
    if (!engine) return;
    const overEdits = !!edits && Object.keys(edits).length > 0;
    setRevision({ words, spoken, working: true, problem: null });
    engine
      .once("approval.revise", {
        approval_id: cardId,
        words,
        expected_revision: contentRevision,
        ...(overEdits ? { edits } : {}),
      })
      .then(answerOf)
      .then(
        ({ card }) => {
          setRevision({
            words,
            spoken,
            working: false,
            problem: null,
            appliedRevision: card.content_revision ?? 1,
          });
          onRevised?.(card, overEdits);
        },
        (error: unknown) => setRevision({ words, spoken, working: false, problem: reason(error) }),
      );
  };
  const undo = () => {
    if (!engine) return;
    engine
      .once("approval.revise_undo", {
        approval_id: cardId,
        expected_revision: revision?.appliedRevision ?? contentRevision,
      })
      .then(
        () => setRevision(null),
        (error: unknown) =>
          setRevision((now) => now && { ...now, working: false, problem: reason(error) }),
      );
  };
  return {
    revision,
    revise: engine ? revise : null,
    undo,
    forget: () => setRevision(null),
  };
}

/** "Heard “make it shorter”. Changing it…", then the change made with Undo, or why not. */
export function RevisionBar({ revision, onUndo }: { revision: Revision; onUndo: () => void }) {
  if (revision.problem)
    return (
      <p role="alert" className="m-0 text-meta font-medium text-ink">
        {revision.problem}
      </p>
    );
  return (
    <div
      role="status"
      className="flex items-center gap-3 rounded-[10px] bg-paper px-3.5 py-2.5 text-meta text-ink shadow-[inset_0_0_0_1px_var(--color-hair-2)]"
    >
      <span className="min-w-0 flex-1">
        {revision.spoken && <span className="text-ink-3">Heard </span>}“{revision.words}”.{" "}
        <b className="font-medium">
          {revision.working ? "Changing it…" : "Changed. It waits for your yes."}
        </b>
      </span>
      {!revision.working && (
        <Button size="sm" variant="plain" onClick={onUndo}>
          Undo
        </Button>
      )}
    </div>
  );
}

/** A newer version of the card arrived while the user had unsent edits in it (Atlas rewrote it, or
 * another window changed it): their edits stay in the fields until they choose. */
export function NewVersion({ onKeep, onUse }: { onKeep: () => void; onUse: () => void }) {
  return (
    <div
      role="group"
      aria-label="Atlas rewrote this draft"
      className="flex flex-wrap items-center gap-2 rounded-[10px] bg-paper px-3.5 py-2.5 text-meta text-ink shadow-[inset_0_0_0_1px_var(--color-hair-2)]"
    >
      <span className="min-w-0 flex-1">Atlas rewrote this draft. Your edits are still here.</span>
      <Button size="sm" variant="plain" onClick={onKeep}>
        Keep your edits
      </Button>
      <Button size="sm" variant="plain" onClick={onUse}>
        Use Atlas's version
      </Button>
    </div>
  );
}

/** Each kind's example in the Change box: a change that kind of card takes, so a quote never
 * suggests a meeting's "Thursday" (verification 2026-11-07). A kind with no one obvious change
 * says how to ask. */
const ASK_ANY = "Say what to change, as you would to Atlas";
const CHANGE_EXAMPLE: Record<ApprovalKind, string> = {
  "email.send": "Make it warmer",
  "calendar.change": "Say Thursday instead",
  "google.request": ASK_ANY,
  "microsoft.request": ASK_ANY,
  "slack.send": "Make it warmer",
  "crm.change": "Make the amount $12,000 instead",
  "notes.append": "Add the next step too",
  "imessage.send": "Make it warmer",
  "credits.spend": "Only the first 50 people",
  "instantly.send": "Start on Monday instead",
  "browser.send": "Use my work email instead",
  "app.launch": ASK_ANY,
  "finance.write": "Make it $500 instead",
  "finance.buy": "Buy just one",
  "tool.action": ASK_ANY,
  "sales.quote": "Say fewer people, or 3 months instead",
  "rule.change": "Only for emails from Acme",
  "auto_review.action": ASK_ANY,
  "mac_app.use": ASK_ANY,
  "skill.save": "Leave out the last step",
  "lessons.offer": ASK_ANY,
};

/** "Change it", clicked: the change typed in the user's own words, as they would say it, with an
 * example that fits the card's `kind`. */
export function ChangeInWords({
  kind,
  onChange,
  onCancel,
}: {
  kind: ApprovalKind;
  onChange: (words: string) => void;
  onCancel: () => void;
}) {
  const [words, setWords] = useState("");
  return (
    <form
      aria-label="Change it in words"
      className="flex flex-wrap items-center gap-2 border-t border-hair-2 pt-3"
      onSubmit={(event) => {
        event.preventDefault();
        if (words.trim()) onChange(words.trim());
      }}
    >
      <input
        aria-label="What should change?"
        placeholder={CHANGE_EXAMPLE[kind]}
        autoFocus
        value={words}
        onChange={(event) => setWords(event.target.value)}
        className="h-8 min-w-0 flex-1 rounded-[10px] bg-paper-2 px-2.5 text-body shadow-[inset_0_0_0_1px_var(--color-hair)] outline-none focus:shadow-[inset_0_0_0_1.5px_var(--color-ink)]"
      />
      <Button type="button" size="sm" variant="ghost" onClick={onCancel}>
        Cancel
      </Button>
      <Button type="submit" size="sm" variant="primary" disabled={!words.trim()}>
        Change it
      </Button>
    </form>
  );
}
