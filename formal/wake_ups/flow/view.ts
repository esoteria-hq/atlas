// The user's flow: a new email reaches Atlas, the Decision model judges it, its Wake-up works and
// lands as a card on Needs you, a Finding, a result, or nothing; the Next check that Wake-up set on
// the Open item comes back, in the user's chat that opened the item (a Comeback) or as a Wake-up.

type Vars = { [name: string]: any };

const E = "100";

const LANDED: { [landing: string]: string } = {
  card: "Landed: a card on Needs you",
  Finding: "Landed: a Finding in Today's output",
  result: "Landed: a result in Today's output",
  nothing: "Ended showing nothing",
};

const email = (v: Vars): string => {
  switch (v.eRow) {
    case "none":
      return "No new email";
    case "cancelled":
      return "Left asleep";
    case "pending":
      return v.eSaid === "yes" ? "Wake-up waits to start" : "The Decision model judges it";
    default:
      switch (v.status[E]) {
        case "ready":
          return "Wake-up waits to start";
        case "running":
          return "Atlas works on it";
        case "completed":
          return LANDED[v.eLanded] ?? "Landed";
        default:
          return "Wake-up stopped";
      }
  }
};

const check = (v: Vars): string => {
  if (!v.itemOpen) return "Item closed";
  if (v.checkAt === 0) return "No check: waits for news";
  if (v.checkAt > v.clock) return "Next check set for later";
  const work = String(v.checkAt);
  const comeback = v.kind[work] === "comeback";
  switch (v.status[work]) {
    case "none":
      return "Next check due";
    case "ready":
      return comeback ? "Comeback waits for its turn" : "Check's Wake-up waits to start";
    case "running":
      return comeback ? "Atlas comes back in your chat" : "Atlas checks the item";
    default:
      return "Next check due";
  }
};

export const title = "A new email, its Wake-up, and the check that comes back";

export const state = (v: Vars) => ({
  "The new email": email(v),
  "The item's Next check": check(v),
});

export const group = (v: Vars): string => {
  const running = Object.values(v.status).includes("running");
  if (running) return "Atlas works";
  const ready = Object.values(v.status).includes("ready") || v.eRow === "pending";
  return ready ? "waiting to start" : "quiet";
};

export const colors = {
  "Atlas works": "blue",
  "waiting to start": "yellow",
  quiet: "tan",
};

export const step = (action: string, from: Vars, to: Vars): string | null => {
  switch (action) {
    case "EmailArrives":
      return "a new email arrives";
    case "DecisionModelAsked":
      return null;
    case "DecisionModelAnswers":
      return to.eRow === "cancelled" ? "the Decision model leaves Atlas asleep" : "it wakes Atlas";
    case "WakeUpAdmitted":
      return null;
    case "Pickup":
      return to.status[E] === "running" && from.status[E] !== "running"
        ? "Atlas picks it up"
        : "Atlas picks the check up";
    case "RunWritesItem":
      if (!to.itemOpen) return "the run closes the item";
      return to.checkAt === 0 ? "the run leaves it waiting for news" : "the run sets a later check";
    case "RunEnds":
      if (from.status[E] === "running" && to.status[E] === "completed") {
        return {
          card: "it leaves you a card",
          Finding: "it notes a Finding",
          result: "it acts and records the result",
          nothing: "it ends with nothing to show",
        }[to.eLanded as string] ?? "it ends";
      }
      return to.checkAt > to.clock ? "the check fails: it tries again later" : "the check ends";
    case "Tick":
      return "time passes";
    case "CheckComesDue":
      return to.newest === to.checkAt
        ? "it comes back in your chat"
        : "it starts a Wake-up";
    default:
      return null;
  }
};
