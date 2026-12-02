// Onboarding as other pages use it: the permission checklist and its rows (Settings › This Mac
// shows the same ones), and where the window lands when nothing else holds it.
export { type GrantChecklist, useGrantChecklist } from "./GrantChecklist";
export { askWord, type GrantRow, rowsFor, shownRows, stuckSwitch } from "./grant-rows";
export { landingPlace } from "./landing";
