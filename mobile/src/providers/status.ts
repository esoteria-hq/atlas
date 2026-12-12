export function messageFor(value: unknown, secret = "") {
  const message =
    value instanceof Error
      ? value.message
      : typeof value === "string"
        ? value
        : "Atlas couldn’t update this setting.";
  const key = secret.trim();
  return key ? message.split(key).join("••••") : message;
}
export const splitLines = (text: string) =>
  text
    .split("\n")
    .map((line) => line.trim())
    .filter(Boolean);
export function downloading(received?: number | null, total?: number | null) {
  return total && received !== null && received !== undefined
    ? "Downloading · " +
        Math.min(100, Math.floor((100 * received) / total)) +
        "%"
    : "Downloading…";
}
export type Role = "main" | "helpers" | "background";
export function activeModel(
  view: {
    use: string;
    model: string | null;
    subscription: { name: "claude" | "chatgpt"; model?: string | null } | null;
    background?: { model: string } | null;
    subagent?:
      | { mode: "inherit" }
      | { mode: "subscription" | "provider"; model: string };
  },
  role: Role,
) {
  if (role !== "main") {
    const chosen = role === "helpers" ? view.subagent : view.background;
    return chosen && "model" in chosen ? chosen.model : "Use the main model";
  }
  if (view.subscription)
    return (
      view.subscription.model ||
      (view.subscription.name === "claude" ? "Claude" : "ChatGPT") +
        " subscription"
    );
  if (view.use === "needs-key") return "Connect a provider";
  if (view.use === "key-refused") return "Key refused";
  return view.model || "Atlas default";
}
