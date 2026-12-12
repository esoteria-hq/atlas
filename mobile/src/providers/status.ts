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
