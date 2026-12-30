// What an MCP server's address says about whose it is.

/** The company's own site, less the machine's name: null while it isn't an address. */
export function websiteOf(url: string): string | null {
  try {
    const host = new URL(url).hostname.replace(/^(?:mcp|api|app|www|remote)\./i, "");
    return host || null;
  } catch {
    return null;
  }
}

/** A first name for a server: `https://mcp.linear.app/sse` is Linear. Empty for a bare machine. */
export function nameOfAddress(url: string): string {
  const parts = websiteOf(url)?.split(".") ?? [];
  if (parts.length < 2 || parts.every((part) => /^\d+$/.test(part))) return "";
  const shared = parts.length > 2 && /^(?:co|com|org|net|ac|gov)$/.test(parts.at(-2) ?? "");
  const word = parts.at(shared ? -3 : -2);
  return word ? word.charAt(0).toUpperCase() + word.slice(1) : "";
}
