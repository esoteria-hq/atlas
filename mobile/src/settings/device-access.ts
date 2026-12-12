export type Grant = { granted: boolean; canAskAgain: boolean };
export function accessFor(access: Grant | null) {
  if (!access) return "unavailable";
  if (access.granted) return "allowed";
  return access.canAskAgain ? "ask" : "settings";
}
