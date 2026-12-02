// The user's flow at a sign-in Atlas can't pass alone, drawn from formal/sign_ins/SignIns.tla
// (formal/sign_ins/flow/README.md says how to draw it again and which steps it hides).

type Vars = {
  task: "running" | "waiting" | "ready" | "stopped" | "completed";
  why: "none" | "answer" | "sign-in";
  asks: number;
  kindOf: { [ask: number]: "none" | "form" | "connect" | "screen" };
  answering: { [ask: number]: "idle" | "filling" | "releasing" | "taking" };
  held: { [ask: number]: boolean };
  holding: boolean;
  userStopped: boolean;
};

const answering = (v: Vars) => (v.asks > 0 ? v.answering[v.asks] : "idle");

export const state = (v: Vars): string => {
  const typing = answering(v) === "filling" || answering(v) === "releasing";
  if (v.task === "stopped") return typing ? "Stopped while what you typed goes in" : "Stopped";
  if (v.task === "completed") return "Done";
  if (v.task === "running" || v.task === "ready") {
    if (v.userStopped) return "Working again after your Stop";
    return v.asks === 0 ? "Atlas works" : "Atlas carries on";
  }
  if (typing) return "Typing what you entered";
  if (answering(v) === "taking" || v.holding) return "You hold the Screen";
  if (v.why === "sign-in") return "Asks you to take over";
  if (v.kindOf[v.asks] === "connect") return "Connect card waits on you";
  return "Secure Form waits on you";
};

const ASKED = {
  form: "Atlas needs a password or code: a Secure Form",
  connect: "the app can be connected: a Connect card",
  screen: "nothing else signs in: Atlas asks for the Screen",
  none: null,
};

// The chart keeps the Stop that races a Submit, and one Stop while Atlas works.
const DRAWN_STOPS = new Set(["Typing what you entered", "Atlas carries on"]);

export const step = (action: string, from: Vars, to: Vars): string | null => {
  switch (action) {
    case "RunAsks":
      return ASKED[to.kindOf[to.asks]];
    case "RunEnds":
      return from.asks === 0
        ? "a saved login signs in, or none is needed: Atlas finishes"
        : "Atlas finishes";
    case "Submit":
      return "you press Submit";
    case "FillAnswers":
      if (to.answering[to.asks] === "releasing") {
        return to.held[to.asks]
          ? "a field is missing: Atlas holds its value a while"
          : "the page takes what you typed";
      }
      return "the page refuses it, or its answer is lost";
    case "Released":
      return "Atlas reads the receipt";
    case "Dismiss":
      return "you press Dismiss";
    case "OnScreen":
      return "you choose Do it on the screen";
    case "TakenOver":
      return "the Screen is yours";
    case "TakeOver":
      return "you take over";
    case "HandBack":
      return from.holding ? "you hand back" : "you hand back without taking it";
    case "ConnectAnswered":
      return "you connect it, or press Not now";
    case "UserWrites":
      return "you write in the chat";
    case "Stop":
      return DRAWN_STOPS.has(state(from)) ? "you press Stop" : null;
    case "Claim":
      return "Atlas picks the work up";
    case "Remap":
      return "Atlas types a missed field into its new place";
    case "TooLate":
      return "your answer comes after the work ended: the form ends";
    case "WindowPasses":
    case "Upkeep":
      return "Atlas forgets what you typed";
    case "Restart":
      return "Atlas restarts";
    default:
      return null;
  }
};

export const group = (v: Vars): string => {
  if (v.task === "stopped" || v.task === "completed") return "ended";
  if (v.task === "running" || v.task === "ready") return "atlas";
  return "you";
};

export const colors = { you: "orange", atlas: "blue", ended: "tan" };

export const title = "Atlas at a sign-in it can't pass alone";
