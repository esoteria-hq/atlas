// The user's flow with their own routine: they set it up, it runs at its time and writes its
// document, and they pause, resume or stop it, or stop one run and try it again.

type Vars = { [name: string]: any };

const runs = (v: Vars): string[] => Object.values(v.task) as string[];

// What Routines shows of the routine. A Pause that waits on the cloud computer has switched the
// routine off but not yet fenced its runs.
const routine = (v: Vars): string => {
  if (!v.saved) return "Not set up";
  if (v.pausing && v.fence !== "stopped")
    return v.enabled ? "On, a Pause still finishing" : "Pausing";
  if (v.enabled) return v.fence === "none" ? "On" : "Shown on, its runs held";
  if (v.fence === "paused") return "Paused";
  if (v.fence === "stopped") return "Stopped";
  return "Off";
};

const run = (v: Vars): string => {
  const all = runs(v);
  const working = all.filter((t) => t === "running").length;
  if (working > 1) return "Two runs working";
  if (working === 1) return "A run working";
  if (all.includes("waiting")) return "A run waiting on you";
  if (all.includes("ready")) return "A run queued";
  return "No run going";
};

export const title = "Your routine and its runs";

export const state = (v: Vars) => ({ Routine: routine(v), Run: run(v) });

export const group = (v: Vars): string => {
  const r = routine(v);
  if (r === "Not set up") return "before";
  if (r === "On" || r === "On, a Pause still finishing") return "on";
  if (r === "Shown on, its runs held") return "looks on";
  return "held";
};

export const colors = {
  before: "tan",
  on: "blue",
  held: "purple",
  "looks on": "orange",
};

export const step = (action: string, from: Vars, to: Vars): string | null => {
  switch (action) {
    case "UserSetsUp":
      return "you set it up";
    case "Admit":
      return "its time comes, or you press Run now";
    case "TakeUp":
      return "Atlas takes the run up";
    case "RunEnds":
      return "the run writes its document";
    case "RunWaits":
      return "the run waits on you";
    case "RetryWakes":
      // The same arrow as Continue's: the waiting run is queued again.
      return null;
    case "UserStopsRun":
      return "you stop the run";
    case "Continue":
      return "you press Continue or Try again";
    case "UserPauses":
      return to.pausing ? "you pause it [a run was queued]" : "you pause it";
    case "PauseFences":
      return "the Pause finishes";
    case "UserResumes":
      return from.fence === "stopped" ? "you switch it on again" : "you resume it";
    case "UserStops":
      return "you stop it";
    default:
      return action;
  }
};
