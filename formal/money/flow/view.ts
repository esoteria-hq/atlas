// The user's flow through one purchase: Atlas proposes it, the user approves it with their
// passkey (Ramp) or allows it in Link, or declines; Atlas pays on the site, and it ends paid,
// not paid, or not known until the user says.

type Vars = { [name: string]: any };

export const title = "Buying something for you";

export const state = (v: Vars): string => {
  switch (v.status) {
    case "pending":
      if (v.provider === "ramp") return "Waiting for your Approve";
      return v.link === "approved" ? "Allowed in Link" : "Waiting for you in Link";
    case "sending":
      return "Paying on the site";
    case "sent":
      return "Paid";
    case "failed":
      return "Not paid";
    case "unknown":
      return "Can't tell if it went";
    case "dismissed":
      return "Declined";
    default:
      return String(v.status);
  }
};

export const group = (v: Vars): string => {
  switch (v.status) {
    case "pending":
      return "waits on you";
    case "sending":
      return "Atlas pays";
    case "sent":
      return "paid";
    case "unknown":
      return "not known";
    default:
      return "not paid";
  }
};

export const colors = {
  "waits on you": "orange",
  "Atlas pays": "blue",
  paid: "teal",
  "not known": "pink",
  "not paid": "tan",
};

export const step = (action: string, from: Vars, to: Vars): string | null => {
  switch (action) {
    case "YouApprove":
      return "you approve with your passkey";
    case "YouTryAgain":
      return "you try again with your passkey [Ramp Agent Card]";
    case "YouDecline":
      return "you decline, or it expires";
    case "YouBringBack":
      return "you bring it back [Ramp Agent Card]";
    case "YouSayItWent":
      return "you say it went";
    case "YouSayItDidnt":
      return "you say it didn't go";
    case "LinkAllows":
      return "you allow it in Link";
    case "JobHearsLink":
      if (to.status === "sending") return "Atlas pays with Link's one-time card";
      if (to.status === "failed") return "you deny it in Link, or it expires there";
      return "Link still waits for you";
    case "RampStarts":
    case "RampHandsCard":
    case "JobGetsCard":
      return to.status === "failed" ? "not paid, nothing charged" : "Atlas fills the checkout";
    case "EngineHears":
      if (to.status === "sent") return "the site confirms the order";
      if (to.status === "failed") return "not paid, nothing charged";
      return "Atlas can't tell whether it went";
    case "EngineGivesUp":
      return "Atlas can't tell whether it went";
    case "JobRuns":
      return to.status === "unknown" ? "Atlas can't tell whether it went" : "Atlas asks Link";
    // Steps that stay in one chart state, which the chart doesn't draw.
    case "YouSign":
      return "you touch your passkey";
    case "LinkDenies":
      return "you deny it in Link";
    case "LinkExpires":
      return "it expires in Link";
    case "SiteClicks":
      return "the site answers";
    case "AnswerLost":
      return "an answer comes too late";
    case "JobCutOff":
      return "Atlas's Link check is cut off";
    default:
      // Done: an ended purchase stays where it is.
      return null;
  }
};
