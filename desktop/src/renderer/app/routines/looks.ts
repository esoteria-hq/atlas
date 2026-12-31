// The icon and the ink for what a routine makes, by its words, and for the starts Atlas lists by
// their own. Nothing here knows a page, so a work area can draw a routine's card too.
import type { IconName } from "../../components/icon";
import { lightOfIcon } from "../../components/icon-light";
import type { Looks } from "./runs-ahead";

/** What it makes, from what it does: a message to send says more than what it is about. */
const MAKES: readonly (readonly [RegExp, IconName])[] = [
  [/\b(drafts?|drafted|nudges?|repl(y|ies)|e?mails?|inbox|newsletters?)\b/i, "mail"],
  [/\b(reports?|recaps?|write.ups?|summar(y|ies)|newsletter)\b/i, "doc"],
  [/\b(slack|posts?|messages?|sends? (your |the )?(team|channel))\b/i, "chat"],
];
const ABOUT: readonly (readonly [RegExp, IconName])[] = [
  [/\b(meetings?|calendar|1:1s?|one.on.ones?|week ahead)\b/i, "cal"],
  [/\b(numbers|metrics|dashboards?|kpis?)\b/i, "dashboard"],
  [/\b(invoices?|bills?|expenses?|receipts?|spend(ing)?)\b/i, "invoice"],
  [/\b(prospects?|prospecting|leads?|outreach)\b/i, "target"],
  [/\b(pull requests?|repos?|code|builds?|deploys?)\b/i, "eng"],
  [/\b(market|news|competitors?|research)\b/i, "research"],
  [/\b(customers?|clients?|people|contacts?|check.ins?)\b/i, "people"],
  [/\b(deals?|renewals?)\b/i, "tag"],
  [/\b(pipeline|forecasts?|revenue|sales)\b/i, "trend"],
  [/\b(docs?|documents?|notes?|writes)\b/i, "doc"],
];

const found = (list: typeof MAKES, words: string) => list.find(([of]) => of.test(words))?.[1];

/** The icon for a routine's words: what its name says it makes, then what it does, then what
 * either is about. */
export const iconFor = (name: string, does = ""): IconName | undefined =>
  found(MAKES, name) ?? found(MAKES, does) ?? found(ABOUT, name) ?? found(ABOUT, does);

export const looksOf = (icon: IconName): Looks => ({ icon, light: lightOfIcon(icon) ?? "dawn" });

/** The starts Atlas lists, by their id. */
export const MARKS: Readonly<Record<string, IconName>> = {
  "replies-i-owe": "mail",
  "meeting-prep": "cal",
  "week-ahead": "list",
  "pipeline-recap": "deals",
  "deals-gone-quiet": "deals",
  "customer-check-ins": "people",
  "overnight-prospecting": "target",
  "account-news": "watch",
  "manager-one-on-one-prep": "person",
  "companies-to-contact": "mail",
};
