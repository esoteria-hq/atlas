// The user's flow for formal/chat_cards: an email draft in a chat, from Atlas drafting it to
// Atlas carrying on once it went or didn't.

type Vars = {
  status: string;
  asked: boolean;
  known: boolean;
  turn: string;
};

export const title = "You ask Atlas to email someone: the draft card in your chat";

const outcome = (v: Vars, what: string): string => {
  if (v.known) return `${what}, Atlas told`;
  return v.turn === "going" ? `${what}, Atlas's turn still going` : `${what}, Atlas never told`;
};

export const state = (v: Vars): string => {
  switch (v.status) {
    case "pending":
      // An edit keeps the draft waiting: the chart doesn't draw it.
      return "Draft waiting";
    case "sending":
      return "Sending";
    case "sent":
      return outcome(v, "Sent");
    case "failed":
      return outcome(v, "Didn't go");
    case "unknown":
      return v.asked ? "Not sure it went, asks you" : "Not sure it went, Atlas looks";
    case "dismissed":
      return "Discarded";
    default:
      return "Chat forgotten";
  }
};

const woken = (to: Vars): string =>
  to.known ? "Atlas is woken" : "[while Atlas's turn is going]";

export const step = (action: string, from: Vars, to: Vars): string | null => {
  switch (action) {
    case "UserSends":
    case "UserTypesSendIt":
      return "you press Send or type “send it”";
    case "UserDenies":
      return "you press Discard";
    case "UserEdits":
      return "you edit the draft";
    case "AtlasSetsItAside":
      return "Atlas sets it aside (Stop, a newer draft)";
    case "BringBack":
      return "you bring it back";
    case "TryAgain":
      return "you press Try again";
    case "UserAnswers":
      return to.status === "sent" ? "you say it went" : "you say it didn't";
    case "LooksFirst":
      return "Atlas finds the last try went";
    case "ProviderAnswers":
      if (to.status === "sent") return `the mailbox takes it; ${woken(to)}`;
      if (to.status === "failed") return `the send fails; ${woken(to)}`;
      if (to.status === "unknown") return "no answer from the mailbox";
      return "the mailbox needs reconnecting";
    case "LooksForIt":
    case "RecoversIt":
      if (to.status === "sent") return `Atlas finds it sent; ${woken(to)}`;
      if (to.status === "failed") return `Atlas finds it didn't go; ${woken(to)}`;
      return "Atlas can't tell";
    case "TurnCalls":
      return "Atlas's turn reads it before its next step";
    case "TurnEnds":
      return to.known && !from.known
        ? "Atlas's turn ends having missed it; Atlas is woken"
        : "Atlas's turn ends";
    case "Tries":
      return "Atlas sends it";
    case "Lands":
      return "a late try lands";
    case "NeverLands":
      return "a late try can no longer land";
    default:
      return action;
  }
};

export const group = (v: Vars): string => {
  switch (v.status) {
    case "pending":
      return "waiting";
    case "sending":
    case "unknown":
      return "on its way";
    case "dismissed":
      return "set aside";
    default:
      return v.known ? "Atlas told" : "Atlas not told";
  }
};

export const colors = {
  waiting: "blue",
  "on its way": "yellow",
  "set aside": "tan",
  "Atlas told": "teal",
  "Atlas not told": "orange",
};
