/** The address shared by sign-in, the chat socket and authenticated HTTP requests. */
export function serverAddress(raw: string): string {
  const invalid = new Error("Use an HTTPS Atlas address without a password, query or fragment.");
  const text = raw.trim();
  if (!/^https?:\/\/[^/]/i.test(text) || /[\s\\?#]/.test(text)) throw invalid;
  let url: URL;
  try {
    url = new URL(text);
  } catch {
    throw invalid;
  }
  if (url.username || url.password) throw invalid;
  if (url.protocol === "http:" && !["localhost", "127.0.0.1", "[::1]"].includes(url.hostname))
    throw invalid;
  return url.href.replace(/\/+$/, "");
}
