// An email or Slack draft card's approval menu, Grok Bot's "Needs approval ▾" at the left of its
// keys (`.scratch/card-parity/issues/07-draft-card.md`): Allow these recipients (when the engine
// offers a rule for exactly them, `draft_rule`), which rides with the user's Send and is saved to
// Allow automatically only once that send went (`allow_recipients`), shown meanwhile in a rule box,
// or, when the recipients typed can't be allowed, the menu back at Needs approval saying why;
// Needs approval, the card as it is; Send without a draft, which turns the account's drafts off
// (`approval.drafts_off`), so its next send goes with no card after Auto Review; and Manage rules,
// which opens Settings → Auto-review. A card the user's own Ask first rule paused has no menu.
// Above the keys, why Auto Review didn't let it go at once, when a block brought it here
// (`auto_review_reason`; unsaid on a paused card, whose rule box says so).
import { use } from "react";
import type { ApprovalCard } from "../../../contract/generated";
import { useDraftMenu } from "../../api/draft-mode";
import { CardProblem, CardRuleBox } from "../../components/card-frame";
import { Icon } from "../../components/icon";
import { buttonVariants } from "../../components/ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuRadioGroup,
  DropdownMenuRadioItem,
  DropdownMenuTrigger,
} from "../../components/ui/dropdown-menu";
import { NavigatorContext } from "../../store/nav";

const NEEDS_APPROVAL = "Needs approval";
const ALLOW_RECIPIENTS = "Allow these recipients";
const SEND_WITHOUT_DRAFT = "Send without a draft";
const MANAGE_RULES = "Manage rules";
const ADDING_RULE = "Adding to your Allow rules";
const CANT_ALLOW = "Can't allow these recipients";

type Mode = "allow" | "needs" | "send";

/** Whether `card` has the menu: an email or Slack draft card no Ask first rule of the user's
 * paused. */
export const hasApprovalMenu = (card: ApprovalCard): boolean =>
  !!card.draft_mode && !card.paused_by_rule;

/** Whether the engine offers Allow these recipients on `card`. */
export const offersRecipients = (card: ApprovalCard): boolean =>
  card.draft_mode === "draft" && !!card.draft_rule && !card.draft_rule_saved;

export function NeedsApprovalMenu({
  card,
  deciding,
  allowRecipients,
  cantAllow = null,
  onAllowRecipients,
}: {
  card: ApprovalCard;
  deciding: boolean;
  /** The user chose Allow these recipients: their Send carries it. */
  allowRecipients: boolean;
  /** Chosen, but the recipients typed can't be allowed: the engine's why ("more than 10
   * people"), empty when it gave none. The menu reads Needs approval meanwhile. */
  cantAllow?: string | null;
  onAllowRecipients: (allow: boolean) => void;
}) {
  const { sendWithoutDraft, problem } = useDraftMenu(card.id);
  const navigator = use(NavigatorContext);
  const offered = offersRecipients(card);
  const mode: Mode =
    card.draft_mode === "send" ? "send" : allowRecipients && offered ? "allow" : "needs";
  const words: Record<Mode, string> = {
    allow: ALLOW_RECIPIENTS,
    needs: NEEDS_APPROVAL,
    send: SEND_WITHOUT_DRAFT,
  };
  const choose = (chosen: string) => {
    if (chosen === "send") sendWithoutDraft();
    else onAllowRecipients(chosen === "allow");
  };
  return (
    <span className="flex min-w-0 flex-wrap items-center gap-2">
      <DropdownMenu>
        <DropdownMenuTrigger
          disabled={deciding}
          className={buttonVariants({ variant: "ghost", size: "sm" })}
        >
          {words[mode]}
          <Icon name="down" size="s" />
        </DropdownMenuTrigger>
        <DropdownMenuContent aria-label="Approval" align="start" className="w-60">
          <DropdownMenuRadioGroup value={mode} onValueChange={choose}>
            {offered && (
              <DropdownMenuRadioItem value="allow" title={card.draft_rule ?? undefined}>
                {ALLOW_RECIPIENTS}
              </DropdownMenuRadioItem>
            )}
            {/* Drafts come back on in Settings, never from a card. */}
            <DropdownMenuRadioItem value="needs" disabled={mode === "send"}>
              {NEEDS_APPROVAL}
            </DropdownMenuRadioItem>
            <DropdownMenuRadioItem value="send" disabled={mode === "send"}>
              {SEND_WITHOUT_DRAFT}
            </DropdownMenuRadioItem>
          </DropdownMenuRadioGroup>
          <div role="separator" className="mx-1 my-1 h-px bg-hair-2" />
          <DropdownMenuItem onSelect={() => navigator?.go("settings", { tab: "reach" })}>
            {MANAGE_RULES}
          </DropdownMenuItem>
        </DropdownMenuContent>
      </DropdownMenu>
      {cantAllow !== null && (
        <span role="status" className="text-meta text-ink-2">
          {cantAllow ? `${CANT_ALLOW}: ${cantAllow}.` : `${CANT_ALLOW}.`}
        </span>
      )}
      {problem && <CardProblem>{problem}</CardProblem>}
    </span>
  );
}

/** The rule Allow these recipients will add once the Send went. */
export function AddingRecipients({ rule }: { rule: string }) {
  return <CardRuleBox label={ADDING_RULE}>{rule}</CardRuleBox>;
}
