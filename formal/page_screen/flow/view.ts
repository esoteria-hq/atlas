// The user's flow in the Screen pane: watching Atlas browse, taking over and handing back,
// switching tabs, and seeing live JPEG frames settle into a crisp PNG without stale overwrites.

type Vars = { [name: string]: any };

const desiredTab = (v: Vars): string =>
  v.holder === "user" && v.userTab !== "none" ? v.userTab : v.atlasTab;

const control = (v: Vars): string => {
  if (v.holder === "atlas") {
    return v.autoActive ? "Atlas acting" : "Atlas holds control";
  }
  return v.autoActive ? "Taking over, Atlas finishing" : "You hold control";
};

const screen = (v: Vars): string => {
  if (!v.viewerConnected) return "Pane closed";
  if (v.lensTab !== desiredTab(v) || v.shownKind === "none") return "Aiming at tab";
  return v.shownKind === "crisp" ? "Crisp page" : "Live stream";
};

export const title = "Watching and taking over Atlas's browser";

export const state = (v: Vars) => ({ Control: control(v), Screen: screen(v) });

export const group = (v: Vars): string => {
  if (v.holder === "atlas") return "atlas";
  return v.autoActive ? "handoff" : "you";
};

export const colors = {
  atlas: "blue",
  handoff: "orange",
  you: "teal",
};

export const step = (action: string, _from: Vars, to: Vars): string | null => {
  switch (action) {
    case "AtlasStepStarts":
      return "Atlas starts a browser step";
    case "AtlasStepEnds":
      return "Atlas finishes its step";
    case "AtlasSwitchesTab":
    case "UserSwitchesTab":
      return "the active tab changes";
    case "UserTakesOver":
      return "you press Take over";
    case "UserHandsBack":
      return "you press Hand back";
    case "ViewerConnects":
      return "you open the Screen pane";
    case "ViewerDisconnects":
      return "you close the Screen pane";
    case "LookAim":
      return "the pane aims at the current tab";
    case "ScreencastFrame":
      return "a live JPEG frame arrives";
    case "StartCrispCapture":
      return null;
    case "FinishCrispCapture":
      return to.shownKind === "crisp" ? "the page settles into a crisp PNG" : null;
    case "ViewerSendsInput":
    case "WorkDispatchesInput":
      return null;
    default:
      return action;
  }
};
