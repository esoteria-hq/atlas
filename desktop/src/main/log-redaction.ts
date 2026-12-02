// Credentials are removed from desktop diagnostics before files, console output or error beats.
const LABELLED =
  /(\b(?:[A-Za-z][A-Za-z0-9_-]*[_-])?(?:password|passwd|api[_-]?key|(?:access|refresh|id)[_-]?token|client[_-]?secret|secret(?:[_-]?key)?|token|(?:proxy[-_])?authorization)\b["']?\s*[:=]\s*)("(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|[^\s"',;&]+)/gi;

/** Keep diagnostic words while masking labelled credentials and known values and their encodings. */
export function scrubLog(text: string, secrets: readonly string[]): string {
  const forms = new Set(
    secrets
      .filter(Boolean)
      .flatMap((value) => [
        value,
        encodeURIComponent(value),
        JSON.stringify(value).slice(1, -1),
        Buffer.from(value).toString("base64"),
        Buffer.from(value).toString("base64url"),
      ]),
  );
  for (const value of [...forms].sort((left, right) => right.length - left.length))
    text = text.split(value).join("[REDACTED]");
  return text
    .replace(/(\bBearer\s+)[A-Za-z0-9._~+/=-]+/gi, "$1[REDACTED]")
    .replace(
      /(\b(?:Proxy-)?Authorization["']?\s*[:=]\s*["']?Basic\s+)[A-Za-z0-9+/=_-]+/gi,
      "$1[REDACTED]",
    )
    .replace(LABELLED, (_match, prefix: string, value: string) => {
      const quote = value[0] === '"' || value[0] === "'" ? value[0] : "";
      return `${prefix}${quote}[REDACTED]${quote}`;
    })
    .replace(/(https?:\/\/[^/\s:@]+:)[^@\s/]+(?=@)/gi, "$1[REDACTED]")
    .replace(/([?&]code=)[^&#\s"']+/gi, "$1[REDACTED]");
}
