// An email or Slack draft card's approval menu, "Needs approval ▾" at the left of its keys.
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

export const hasApprovalMenu = (card: ApprovalCard): boolean =>
  !!card.draft_mode && !card.paused_by_rule;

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
  allowRecipients: boolean;
  cantAllow?: string | null;
  onAllowRecipients: (allow: boolean) => void;
}) {
  const { sendWithoutDraft, switching, problem } = useDraftMenu(card.id);
  const navigator = use(NavigatorContext);
  const offered = offersRecipients(card);
  const mode: Mode =
    card.draft_mode === "send" || switching
      ? "send"
      : allowRecipients && offered
        ? "allow"
        : "needs";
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
    <span className="-ml-2.5 flex min-w-0 flex-wrap items-center gap-2">
      <DropdownMenu>
        <DropdownMenuTrigger
          disabled={deciding || switching}
          className={buttonVariants({ variant: "ghost", size: "sm" })}
        >
          <Icon name="shield" size="s" />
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

export function AddingRecipients({ rule }: { rule: string }) {
  return <CardRuleBox label={ADDING_RULE}>{rule}</CardRuleBox>;
}
