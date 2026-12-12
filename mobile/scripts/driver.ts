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

export function target(tree: unknown, label: string): [number, number] | null {
  if (!record(tree) || tree.hidden || tree.isHidden) return null;
  const name =
    tree.label ?? tree.accessibilityLabel ?? tree.AXLabel ?? tree.title;
  const frame = tree.frame ?? tree.AXFrame;
  if (
    (name === label ||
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
  for (const child of Object.values(tree)) {
    const match = target(child, label);
    if (match) return match;
  }
  return null;
}
