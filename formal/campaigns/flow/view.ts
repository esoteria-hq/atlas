// The user's flow through a campaign email: two regions, the campaign as the user sees it in
// Atlas and the email's card. Read by the statechart skill with formal/campaigns/flow/Flow.cfg.

type Vars = {
  status: string;
  rev: number;
  op: { e1: string };
  opRev: { e1: number };
  card: { e1: string };
  req: { e1: string };
};

const campaign: Record<string, string> = {
  draft: "Draft",
  running: "Running",
  paused: "Paused",
  stopped: "Stopped",
  completed: "Done",
};

const email = (v: Vars): string => {
  const card = v.card.e1;
  const req = v.req.e1;
  if (card === "none") return v.op.e1 === "failed" ? "Dropped before its card" : "Not drafted";
  if (card === "pending")
    return v.opRev.e1 === v.rev ? "Card waiting for you" : "Card from before your pause";
  if (card === "sending")
    return req === "idle" || req === "pacing" ? "Approved, waiting its turn" : "Going out";
  return {
    sent: "Sent",
    failed: "Didn't go",
    unknown: "Not sure it went",
    dismissed: "Dismissed",
  }[card] as string;
};

export const state = (v: Vars) => ({ Campaign: campaign[v.status], Email: email(v) });

export const step = (action: string, from: Vars, to: Vars): string | null => {
  switch (action) {
    case "Begin":
      return "Atlas drafts the email";
    case "Propose":
      return "Atlas shows you its card";
    case "Refused":
      return "Atlas drops it: the campaign changed";
    case "Approve":
      return "you approve";
    case "Dismiss":
      return "you dismiss";
    case "Checked":
      return to.card.e1 === "failed" ? "the check refuses it" : "Atlas checks the campaign";
    case "Leaves":
      // Its turn comes: checked again, it goes out or is refused.
      return to.card.e1 === "failed" ? "the check refuses it" : "it goes out";
    case "Takes":
      return "Gmail takes it";
    case "RefusesIt":
      return "Gmail refuses it";
    case "Busy":
      // Gmail is busy and Atlas tries again: back to waiting its turn, as approving shows.
      return null;
    case "Answer":
      return to.card.e1 === "sent" ? "Gmail sends it" : "Gmail refuses it";
    case "CutOff":
      return "the answer is lost";
    case "Look":
      return to.card.e1 === "sent" ? "Atlas finds it in Sent" : "Atlas doesn't find it";
    case "TryAgain":
      return "you press Try again";
    case "Pause":
      // Pausing a draft or a finished campaign repeats what pausing a running one shows.
      return from.status === "running" ? "you pause" : null;
    case "Resume":
      return "you resume";
    case "Stop":
      return from.status === "running" || from.status === "paused" ? "you stop" : null;
    case "Finish":
      return "nothing left to send";
    default:
      return action;
  }
};

export const group = (v: Vars): string => {
  const shown = email(v);
  if (shown === "Approved, waiting its turn" || shown === "Going out") return "going";
  if (shown === "Sent") return "sent";
  if (["Didn't go", "Not sure it went", "Dismissed"].includes(shown)) return "stuck";
  return "to do";
};

export const colors = { "to do": "blue", going: "purple", sent: "teal", stuck: "orange" };

export const title = "A campaign email, from its card to sent, with your Pause, Resume and Stop";
