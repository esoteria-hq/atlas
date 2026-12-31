// An Auto Review card (`auto_review.action`): an action Auto Review blocked or couldn't review.
import { use, useState, type ReactNode } from "react";
import type { ApprovalCard, AutoReviewBlock } from "../../../contract/generated";
import { hasHiddenUnicode } from "../../../shared/command-segments";
import { CardFoot, CardMainKey, CardRuleBox } from "../../components/card-frame";
import { CardMore } from "../../components/card-more";
import { Icon } from "../../components/icon";
import { Button } from "../../components/ui/button";
import { NavigatorContext } from "../../store/nav";
import { press } from "../../store/voice";
import { NOT_NOW } from "../../components/not-now-key";
import { notNowOf } from "./card-bars";
import { Lines } from "./card-parts";
import { fieldWords, valueWords } from "../../lib/field-words";
import { CommandBlock, InlineUnicodeText } from "./command-text";

const COMMAND_APPS = new Set(["Cloud computer", "Mac", "PC", "Windows", "Linux", "Computer"]);

export const ALWAYS_ALLOW = "Always allow";
export const DENY = "Deny";
const PAUSED_BY = "Paused by your Ask first rule";
const PAUSED_BY_SETTING = "Paused by your Needs approval setting";
const ADDED_RULE = "Added to your Allow rules";
export const ALLOW_NEXT_TIME = "Always allow next time";
export const SAVED_TO_ALLOW_RULES = "Saved to your Allow rules";
const COULDNT_SAVE = "Couldn't save. Try again.";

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

export function PausedBySetting({ waiting }: { waiting: boolean }) {
  const navigator = use(NavigatorContext);
  const edit =
    waiting && navigator ? (
      <Button
        size="sm"
        variant="ghost"
        onClick={() => navigator.go("settings", { tab: "connectors" })}
      >
        Edit setting
      </Button>
    ) : undefined;
  return (
    <CardRuleBox label={PAUSED_BY_SETTING} action={edit}>
      This action is set to Needs approval.
    </CardRuleBox>
  );
}

/** Saves the card's rule to Allow automatically, running nothing; only a click saves it. */
export function AllowNextTime({
  card,
  deciding,
  problem,
  onSave,
}: {
  card: ApprovalCard;
  deciding: boolean;
  problem?: string | null | undefined;
  onSave: () => void;
}) {
  const [pressed, setPressed] = useState(false);
  const allowNextTime =
    card.lifecycle.status === "dismissed" ? card.lifecycle.allow_next_time : null;
  if (allowNextTime === "saved")
    return (
      <Button size="sm" variant="ghost" disabled>
        <Icon name="check" size="s" />
        {SAVED_TO_ALLOW_RULES}
      </Button>
    );
  if (allowNextTime !== "offered") return null;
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

export function AutoReviewShown({
  block,
  pausedBy,
  waiting,
  added,
}: {
  block: AutoReviewBlock;
  pausedBy?: string | null | undefined;
  waiting: boolean;
  added: boolean;
}) {
  const ruleBox = !waiting && added ? ADDED_RULE : null;
  const reason = block.reason.trim();
  const rule = block.rule?.trim() ?? "";
  const command = COMMAND_APPS.has(block.app)
    ? block.lines.find((line) => line.label === "Command")
    : undefined;
  const rawLines = block.lines
    .filter((line) => line !== command)
    .map(({ label, value }): [string, string] => plainLine(label, value));
  const hasWebsiteLine = rawLines.some(([label]) => label.toLowerCase() === "website");
  const withSite: [string, string][] =
    block.site && !hasWebsiteLine ? [["Website", block.site], ...rawLines] : rawLines;
  const shownLines: [string, ReactNode][] = withSite.map(([label, value]) => [
    label,
    hasHiddenUnicode(value) ? <InlineUnicodeText text={value} /> : value,
  ]);
  return (
    <div className="flex flex-col gap-1.5">
      <section aria-label={`In ${block.app}`}>
        {command && <CommandBlock command={command.value} className="mb-1" />}
        <Lines lines={shownLines} />
      </section>
      {!pausedBy && !block.review_failed && reason && (
        <p
          data-auto-review-reason=""
          className="m-0 text-meta leading-[1.45] text-ink-3 select-text [overflow-wrap:anywhere]"
        >
          <span className="text-ink-3">Paused because </span>
          <span data-content="" className="font-medium text-ink">
            {reason}
          </span>
        </p>
      )}
      {!pausedBy && block.review_failed && (
        <p className="m-0 text-meta text-ink-3">
          {["Auto Review couldn't check this one.", block.why_failed].filter(Boolean).join(" ")}
        </p>
      )}
      {!pausedBy && waiting && rule && (
        <p
          data-auto-review-rule-preview=""
          className="m-0 rounded-inset bg-paper px-3 py-2 text-faint text-ink-2 shadow-[inset_0_0_0_1px_var(--color-hair-2)] select-text [overflow-wrap:anywhere]"
        >
          <span className="text-ink-3">Always allow will save </span>
          <span data-content="" className="font-medium text-ink">
            “{rule}”
          </span>
        </p>
      )}
      {!pausedBy && block.rule && ruleBox && (
        <CardRuleBox label={ruleBox}>{block.rule}</CardRuleBox>
      )}
    </div>
  );
}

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
  onAlwaysAllow: () => void;
}) {
  const allow = () => press(card.id, "approve", card.yes_word, undefined, card);
  const no = card.paused_by_rule ? NOT_NOW : DENY;
  const deny = () => press(card.id, "dismiss", no, undefined, card);
  const notNow = notNowOf(card, deciding);
  const foldNotNow = !!notNow.key && !!block.rule;
  return (
    <CardFoot
      lit={lit}
      card={card.id}
      menu={
        <CardMore
          align="start"
          items={
            foldNotNow
              ? [
                  {
                    label: NOT_NOW,
                    run: () => press(card.id, "not_now", NOT_NOW, undefined, card),
                    disabled: deciding,
                  },
                ]
              : []
          }
        />
      }
      say={[{ words: card.yes_word, run: allow }, ...notNow.say]}
    >
      {!foldNotNow && notNow.key}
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

/** "Close date" inside a sentence; "CRM" keeps its capitals. */
const inSentence = (words: string) =>
  /^[A-Z]{2}/.test(words) ? words : words.charAt(0).toLowerCase() + words.slice(1);

/** The engine's line in the user's words: {"stage": "Closed lost"} reads "stage to Closed lost". */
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
              `${inSentence(fieldWords(key))} to ${typeof to === "string" ? valueWords(to) : JSON.stringify(to)}`,
          )
          .join("; ");
    } catch {
      return value;
    }
  }
  const named = /^[\w./-]+\.md#(.+)$/.exec(trimmed);
  return named?.[1] ?? valueWords(value);
}
