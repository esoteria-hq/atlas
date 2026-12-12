import type { ReplyRating } from "../../desktop/src/contract/generated";

export function fixtureAddress(state: Record<string, unknown>) {
  const port = state.enginePort;
  if (
    state.fixture !== "productivity" ||
    state.kept ||
    state.installed ||
    state.selfHosted ||
    typeof port !== "number" ||
    !Number.isInteger(port) ||
    port < 1 ||
    port > 65535
  )
    throw new Error("Start a throwaway productivity fixture on this Mac.");
  return "http://127.0.0.1:" + port;
}

function record(value: unknown): value is Record<string, unknown> {
  return !!value && typeof value === "object";
}

export function target(
  tree: unknown,
  label: string,
  match: "first" | "latest" | "caption" = "first",
): [number, number] | null {
  if (!record(tree) || tree.hidden || tree.isHidden) return null;
  if (tree.enabled === false || tree.disabled === true) return null;
  const name =
    tree.label ?? tree.accessibilityLabel ?? tree.AXLabel ?? tree.title;
  const frame = tree.frame ?? tree.AXFrame;
  if (
    (match !== "caption" || tree.role === "text") &&
    (name === label ||
      (label === "Message Atlas" &&
        name === "Message Atlas Talk to Atlas, or type") ||
      (label === "Needs you" &&
        typeof name === "string" &&
        /^Needs you, \d+$/.test(name))) &&
    record(frame)
  ) {
    const [x, y, w, h] = Array.isArray(frame)
      ? frame
      : [frame.x, frame.y, frame.width, frame.height];
    if (
      [x, y, w, h].every(Number.isFinite) &&
      w > 0 &&
      h > 0 &&
      x >= 0 &&
      y >= 0 &&
      x + w <= 1.001 &&
      y + h <= 1.001
    )
      return [x + w / 2, y + h / 2];
  }
  let best: [number, number] | null = null;
  for (const child of Object.values(tree)) {
    const point = target(child, label, match);
    if (!point) continue;
    if (match === "first") return point;
    if (!best || point[1] > best[1]) best = point;
  }
  return best;
}

export function registered(before: string[], after: string[]) {
  const added = after.filter((id) => !before.includes(id));
  if (
    added.length !== 1 ||
    after.length !== before.length + 1 ||
    !before.every((id) => after.includes(id))
  )
    throw new Error("Expected just one new paired device.");
  return added[0];
}

export const promptText = "Draft the Acme renewal";
export const answerText = "Thanks: the renewal follows that.";

export function completed(
  messages: { role: string; text: string; rating?: ReplyRating | null }[],
  rating: ReplyRating | null = null,
) {
  return (
    messages.length === 4 &&
    messages[0].role === "rep" &&
    messages[0].text === promptText &&
    messages[1].role === "atlas" &&
    !messages[1].rating &&
    messages[2].role === "rep" &&
    messages[2].text === "Current" &&
    messages[3].role === "atlas" &&
    messages[3].text === answerText &&
    (messages[3].rating ?? null) === rating
  );
}

export const tabs = [
  ["Needs you", "Waiting"],
  ["Work", "Areas"],
  ["Chats", "Start a new chat"],
  ["More", "Calendar"],
  ["Home", "Search Atlas"],
] as const;
