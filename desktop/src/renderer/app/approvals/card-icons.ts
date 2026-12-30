// The icon each kind of approval card wears, where the app it acts in has no logo of its own.
import type { IconName } from "../../components/icon";
import type { ApprovalCard } from "../../../contract/generated";

export const ICON: Record<ApprovalCard["kind"], IconName> = {
  "email.send": "mail",
  "calendar.change": "cal",
  "google.request": "act",
  "microsoft.request": "act",
  "slack.send": "slack",
  "notes.append": "doc",
  "imessage.send": "chat",
  "crm.change": "crm",
  "browser.send": "browser",
  "credits.spend": "credits",
  "instantly.send": "mails",
  "app.launch": "mails",
  "finance.write": "invoice",
  "finance.buy": "tag",
  "tool.action": "act",
  "rule.change": "rule",
  "auto_review.action": "shield",
  "mac_app.use": "computer",
  "screen_control.lease": "computer",
  "skill.save": "bolt",
  "lessons.offer": "rule",
};
