// The user's flow through one piece of work: they ask, Atlas works, it waits on their card or
// finishes or fails, and they Stop, answer the card, or press Try again or Continue.

type Vars = { [name: string]: any };

// A run of the chat is still at work: it has not reached its end yet.
const runGoing = (v: Vars) =>
  v.session !== "NoRun" && ["started", "going"].includes(v.pc[v.session]);

export const title = "Your work and Atlas's runs";

export const state = (v: Vars): string => {
  switch (v.status) {
    case "none":
      return "Not asked yet";
    case "running":
      return "Atlas is working";
    case "ready":
      return "Queued to carry on";
    case "waiting":
      if (v.wait === "approval") {
        return v.card === "going" ? "Doing what you approved" : "Waiting on your card";
      }
      return "Waiting";
    case "completed":
      return "Done";
    case "failed":
      return "Failed";
    case "stopped":
      return runGoing(v) ? "Stopping" : "Stopped";
    default:
      return String(v.status);
  }
};

export const group = (v: Vars): string => {
  switch (v.status) {
    case "none":
      return "before";
    case "running":
    case "ready":
      return "Atlas works";
    case "waiting":
      return "waits on you";
    default:
      return "ended";
  }
};

export const colors = {
  before: "tan",
  "Atlas works": "blue",
  "waits on you": "orange",
  ended: "purple",
};

export const step = (action: string, from: Vars, to: Vars): string | null => {
  switch (action) {
    case "UserAsks":
      return "you ask";
    case "UserStops":
      return "you press Stop";
    case "UserContinues":
      return from.status === "failed" ? "you press Try again" : "you press Continue";
    case "UserDecidesCard":
      return "you answer the card";
    case "CardSettles":
      return to.status === "ready" ? "the card's action ends" : "the card's action ends [after a Stop]";
    case "Claim":
      return "Atlas picks it up";
    case "RunRecorded":
      return "its run lets go";
    case "RunEnds":
      switch (to.status) {
        case "completed":
          return "Atlas finishes";
        case "failed":
          return "Atlas fails";
        case "waiting":
          return "Atlas leaves you a card";
        case "stopped":
          return "its run ends";
        default:
          return null;
      }
    default:
      return null;
  }
};
