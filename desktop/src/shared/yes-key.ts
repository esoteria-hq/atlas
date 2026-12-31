// The words on a card's yes key: what it does. The engine names every yes but one: a raw request to
// Google or Microsoft is "Run", whatever it does there. Its key takes the verb its title opens with
// ("Share the numbers with Elena"), but only one the request itself bears out, since Atlas wrote
// the title and the request is what goes.
import type { ApprovalCard } from "../contract/generated";

const ENDS = ["Delete", "Remove", "Clear", "Cancel"] as const;
const CHANGES = [
  "Update",
  "Change",
  "Rename",
  "Move",
  "Mark",
  "Edit",
  "Archive",
  "Complete",
] as const;
const MAKES = ["Add", "Create", "Make", "Copy", "Post", "Upload", "Reply", "Send"] as const;
const SHARES = ["Share", "Invite"] as const;

/** The verbs a request bears out, by what its method does there. */
function borneOut(method: string, methodId: string): readonly string[] {
  const does = methodId.split(".").at(-1)?.toLowerCase() ?? "";
  if (method === "DELETE" || /delete|remove|trash|clear/.test(does)) return ENDS;
  if (/invite|share|permission/.test(methodId.toLowerCase())) return SHARES;
  if (method === "PATCH" || method === "PUT" || /update|patch|modify|move/.test(does))
    return CHANGES;
  return method === "POST" ? MAKES : [];
}

export function yesKey(card: ApprovalCard): string {
  if (card.kind === "finance.buy") return card.yes_key ?? card.yes_word;
  const { body } = card;
  if (
    card.yes_word !== "Run" ||
    (body.kind !== "google.request" && body.kind !== "microsoft.request")
  )
    return card.yes_word;
  const { http_method: method, method_id: id } = body.request;
  const verbs = borneOut(method.toUpperCase(), id);
  const [first = ""] = (card.heading || card.summary).split(" ");
  // An ending says so whatever the title says.
  return verbs.find((verb) => verb === first) ?? (verbs === ENDS ? "Delete" : card.yes_word);
}
