// Private Notion, GitHub, and Slack link titles resolved through the engine's connected accounts.
import { useQuery } from "@tanstack/react-query";
import { use } from "react";
import { EngineContext } from "./engine-context";

const MAX_URLS = 20;
const STALE_MS = 5 * 60_000;
const EMPTY: ReadonlyMap<string, string> = new Map();

const URL_CANDIDATE = /(?:^|[\s([{"'“‘<])(https?:\/\/[^\s<>"“”]+)/gi;
const TRAILING_PUNCT = /[.,!?;:'"”’]$/;
const BALANCED_CLOSERS: Record<string, string> = { ")": "(", "]": "[", "}": "{" };

const NOTION_HEX32 = /(?:^|-)[0-9a-f]{32}$/i;
const NOTION_UUID = /(?:^|-)[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
const GITHUB_ISSUE = /^\/([A-Za-z0-9_.-]+)\/([A-Za-z0-9_.-]+)\/(?:issues|pull)\/\d+\/?$/;
const SLACK_ARCHIVE = /^\/archives\/[CGD][A-Z0-9]{2,}(?:\/p\d{7,})?\/?$/;

function trimUrlTrailing(raw: string): string {
  let end = raw.length;
  while (end > 0) {
    const last = raw[end - 1] ?? "";
    if (TRAILING_PUNCT.test(last)) {
      end -= 1;
      continue;
    }
    const opener = BALANCED_CLOSERS[last];
    if (opener) {
      let opens = 0;
      let closes = 0;
      for (let i = 0; i < end; i += 1) {
        if (raw[i] === opener) opens += 1;
        else if (raw[i] === last) closes += 1;
      }
      if (closes > opens) {
        end -= 1;
        continue;
      }
    }
    break;
  }
  return raw.slice(0, end);
}

function isUuidLike(value: string): boolean {
  const trimmed = value.trim();
  return (
    /^[0-9a-f]{32}$/i.test(trimmed) ||
    /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i.test(trimmed)
  );
}

/** Whether `href` points to a private Notion page, GitHub issue/PR, or Slack channel/message. */
export function isPrivateLinkCandidate(href: string): boolean {
  let parsed: URL;
  try {
    parsed = new URL(href);
  } catch {
    return false;
  }
  if (parsed.protocol !== "http:" && parsed.protocol !== "https:") return false;
  const host = parsed.hostname.toLowerCase();
  if (host === "notion.so" || host === "www.notion.so" || host.endsWith(".notion.site")) {
    const peek = parsed.searchParams.get("p");
    if (peek && isUuidLike(peek)) return true;
    const segments = parsed.pathname.split("/").filter(Boolean);
    const tail = segments.at(-1);
    return !!tail && (NOTION_UUID.test(tail) || NOTION_HEX32.test(tail));
  }
  if (host === "github.com" || host === "www.github.com") {
    const match = GITHUB_ISSUE.exec(parsed.pathname);
    if (!match) return false;
    const [, owner, repo] = match;
    return owner !== "." && owner !== ".." && repo !== "." && repo !== "..";
  }
  if (host.endsWith(".slack.com")) {
    return SLACK_ARCHIVE.test(parsed.pathname);
  }
  return false;
}

/** Unique candidate private link URLs found in `text`, in order, capped at the RPC limit. */
export function extractPrivateLinkUrls(text: string): string[] {
  if (!text) return [];
  const found: string[] = [];
  const seen = new Set<string>();
  for (const match of text.matchAll(URL_CANDIDATE)) {
    const raw = match[1];
    if (!raw) continue;
    const href = trimUrlTrailing(raw);
    if (!isPrivateLinkCandidate(href) || seen.has(href)) continue;
    seen.add(href);
    found.push(href);
    if (found.length >= MAX_URLS) break;
  }
  return found;
}

function uniqueCandidates(urls: readonly string[]): string[] {
  const found: string[] = [];
  const seen = new Set<string>();
  for (const url of urls) {
    if (!isPrivateLinkCandidate(url) || seen.has(url)) continue;
    seen.add(url);
    found.push(url);
    if (found.length >= MAX_URLS) break;
  }
  return found;
}

/** Resolved titles for private Notion, GitHub, and Slack links, keyed by URL. */
export function useLinkTitles(
  urls: readonly string[],
  enabled = true,
): ReadonlyMap<string, string> {
  const engine = use(EngineContext);
  const candidates = uniqueCandidates(urls);
  const active = enabled && engine !== null && candidates.length > 0;
  const { data } = useQuery({
    queryKey: ["link-titles", ...candidates] as const,
    queryFn: async () => {
      if (!engine) return EMPTY;
      const result = await engine.request("links.titles", { urls: candidates });
      return new Map(result.titles.map((item) => [item.url, item.title]));
    },
    enabled: active,
    staleTime: STALE_MS,
    retry: false,
  });
  return active && data ? data : EMPTY;
}
