// An Auto Review card (`auto_review.action`): an action Auto Review blocked, or couldn't review, that
// Atlas asks the user to approve. Its title (the card's heading, from the engine) names the app and
// what the action does there, Grok's way ("Allow Atlas to make changes in HubSpot?"). Its body is
// the action line by line as its yes carries it out (a cloud computer command as code), shown as
// Grok Bot's card shows its command; the user's Ask first rule that paused it, when one did
// (`paused_by_rule`); settled, the rule its Always allow added. No reason and no line about how long
// a yes lasts (the user, 2026-11-06: minimal, as Grok Bot's). Its keys are Deny, Always allow (when
// there is a sentence to save) and Allow once, or Deny and Allow without one (the engine's yes
// word), with Not now first off a chat. Expired in a chat, one that came with a rule offers Always
// allow next time on its settled line (`AllowNextTime`).
import { use, useState } from "react";
import type { ApprovalCard, AutoReviewBlock } from "../../../contract/generated";
import { CardFoot, CardMainKey, CardRuleBox } from "../../components/card-frame";
import { Icon } from "../../components/icon";
import { Button } from "../../components/ui/button";
import { NavigatorContext } from "../../store/nav";
import { press } from "../../store/voice";
import { NOT_NOW } from "../../components/not-now-key";
import { notNowOf } from "./card-bars";
import { Lines } from "./card-parts";

export const ALWAYS_ALLOW = "Always allow";
export const DENY = "Deny";
const PAUSED_BY = "Paused by your Ask first rule";
const ADDED_RULE = "Added to your Allow rules";
export const ALLOW_NEXT_TIME = "Always allow next time";
export const SAVED_TO_ALLOW_RULES = "Saved to your Allow rules";
const COULDNT_SAVE = "Couldn't save. Try again.";

/** The rule box of any card the user's own Ask first rule paused, after its body: the rule as
 * saved, and Edit rule, which opens Settings → Auto-review at that rule while the card waits. */
export function PausedByRule({ rule, waiting }: { rule: string; waiting: boolean }) {
  const navigator = use(NavigatorContext);
  const edit =
    waiting && navigator ? (
      <Button
        size="sm"
        variant="ghost"
        onClick={() => navigator.go("settings", { tab: "reach", id: rule })}
      >
        Edit rule
      </Button>
    ) : undefined;
  return (
    <CardRuleBox label={PAUSED_BY} action={edit}>
      {rule}
    </CardRuleBox>
  );
}

/** An expired chat card's key on its settled line, when it came with a rule (the engine's
 * `allow_next_time`): Always allow next time saves that rule to Allow automatically, running
 * nothing and waking no one, and then reads Saved to your Allow rules; a failed save says so and
 * the key stays. Only a click saves it. */
export function AllowNextTime({
  card,
  deciding,
  problem,
  onSave,
}: {
  card: ApprovalCard;
  deciding: boolean;
  /** Why the card's last decision didn't go through, if it didn't. */
  problem?: string | null;
  onSave: () => void;
}) {
  const [pressed, setPressed] = useState(false);
  if (card.allow_next_time === "saved")
    return (
      <Button size="sm" variant="ghost" disabled>
        <Icon name="check" size="s" />
        {SAVED_TO_ALLOW_RULES}
      </Button>
    );
  if (card.allow_next_time !== "offered") return null;
  return (
    <>
      {pressed && !deciding && problem && (
        <span role="alert" className="font-medium text-ink">
          {COULDNT_SAVE}
        </span>
      )}
      <Button
        size="sm"
        variant="ghost"
        disabled={deciding}
        onClick={() => {
          setPressed(true);
          onSave();
        }}
      >
        {ALLOW_NEXT_TIME}
      </Button>
    </>
  );
}

/** The action exactly as it would run under Details, why Auto Review stopped it, and the rule
 * Always allow saves in the rule box while it waits; settled, the box shows only the rule its
 * Always allow added. A card the user's own rule paused says neither, its rule shown in
 * `PausedByRule`. */
export function AutoReviewShown({
  block,
  pausedBy,
  waiting,
  added,
}: {
  block: AutoReviewBlock;
  /** The user's Ask first rule that stopped it, as saved; null when Auto Review did. */
  pausedBy?: string | null;
  /** It still waits for the user's answer. */
  waiting: boolean;
  /** Its Always allow added the rule. */
  added: boolean;
}) {
  // Settled, the box says the rule its Always allow added; while it waits nothing explains the
  // keys, as on Grok Bot's card (the user, 2026-11-06).
  const ruleBox = !waiting && added ? ADDED_RULE : null;
  // A command on the cloud computer reads as code, exactly as it would run.
  const command =
    block.app === "Cloud computer"
      ? block.lines.find((line) => line.label === "Command")
      : undefined;
  return (
    <div className="flex flex-col gap-1.5">
      {/* The action itself, as Grok Bot's card shows its command: never folded away. */}
      <section aria-label={`In ${block.app}`}>
        {command && (
          <pre
            aria-label="Command"
            className="m-0 mb-1 overflow-x-auto rounded-inset bg-paper p-2.5 font-mono text-faint whitespace-pre-wrap break-all text-ink-2"
          >
            {command.value}
          </pre>
        )}
        <Lines
          lines={block.lines
            .filter((line) => line !== command)
            .map(({ label, value }): [string, string] => plainLine(label, value))}
        />
      </section>
      {!pausedBy && block.review_failed && (
        <p className="m-0 text-meta text-ink-3">Auto Review couldn't check this one.</p>
      )}
      {!pausedBy && block.rule && ruleBox && (
        <CardRuleBox label={ruleBox}>{block.rule}</CardRuleBox>
      )}
    </div>
  );
}

/** Its keys: Not now off a chat, Deny (Not now on a card the user's own rule paused), Always
 * allow when there is a rule to save, and the engine's yes word last, as a Mac's default button sits: Allow once beside
 * Always allow, else Allow. Said, the yes word decides it too: it is no money. */
export function AutoReviewKeys({
  card,
  block,
  lit,
  deciding,
  onAlwaysAllow,
}: {
  card: ApprovalCard;
  block: AutoReviewBlock;
  lit: boolean;
  deciding: boolean;
  /** Saving a rule changes what Atlas does from then on: only its own click does it. */
  onAlwaysAllow: () => void;
}) {
  const allow = () => press(card.id, "approve", card.yes_word, undefined, card);
  const no = card.paused_by_rule ? NOT_NOW : DENY;
  const deny = () => press(card.id, "dismiss", no, undefined, card);
  const notNow = notNowOf(card, deciding);
  return (
    <CardFoot lit={lit} card={card.id} say={[{ words: card.yes_word, run: allow }, ...notNow.say]}>
      {notNow.key}
      <Button
        size="sm"
        variant={no === DENY ? "decline" : "ghost"}
        disabled={deciding}
        onClick={deny}
      >
        {no}
      </Button>
      {block.rule && (
        <Button size="sm" variant="ghost" disabled={deciding} onClick={onAlwaysAllow}>
          {ALWAYS_ALLOW}
        </Button>
      )}
      <CardMainKey disabled={deciding} onClick={allow}>
        {card.yes_word}
      </CardMainKey>
    </CardFoot>
  );
}

/** The engine's line in the user's words: a change set ({"stage": "Closed lost"}) reads "stage to
 * Closed lost", and a record kept in Atlas's own notes (companies/acme.md#Acme pilot) reads by its
 * name, "Acme pilot" (both critics, 2026-10-30). Anything else is shown as the engine wrote it. */
export function plainLine(label: string, value: string): [string, string] {
  const words: Record<string, string> = { Record: "Where", Changes: "Change" };
  return [words[label] ?? label, plainValue(value)];
}

function plainValue(value: string): string {
  const trimmed = value.trim();
  if (trimmed.startsWith("{")) {
    try {
      const parsed: unknown = JSON.parse(trimmed);
      if (parsed && typeof parsed === "object" && !Array.isArray(parsed))
        return Object.entries(parsed)
          .map(
            ([key, to]) =>
              `${key.replaceAll("_", " ")} to ${typeof to === "string" ? to : JSON.stringify(to)}`,
          )
          .join("; ");
    } catch {
      return value;
    }
  }
  const named = /^[\w./-]+\.md#(.+)$/.exec(trimmed);
  return named?.[1] ?? value;
}
