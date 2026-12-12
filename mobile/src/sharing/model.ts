import type {
  ShareCreateParams,
  ShareListResult,
} from "../../../desktop/src/contract/generated";

export const durations = [1, 7, 30];
export type Access =
  { kind: "people"; text: string } | { kind: "link"; days: number };

export function createParams(
  file_id: string,
  access: Access,
): ShareCreateParams {
  if (access.kind === "link") {
    if (!durations.includes(access.days))
      throw new Error("Choose how long the link should work.");
    return { file_id, expires_in_days: access.days };
  }
  const people: string[] = [];
  const seen = new Set<string>();
  for (const address of access.text.split(/[\s,;]+/).filter(Boolean)) {
    if (address.length > 254 || !/^[^@]+@[^@]+$/.test(address))
      throw new Error("Check each email address before creating a link.");
    const key = address.toLowerCase();
    if (!seen.has(key)) people.push(address);
    seen.add(key);
  }
  if (!people.length) throw new Error("Enter at least one email address.");
  return { file_id, people };
}

export function sharingState(online: boolean, data?: ShareListResult) {
  if (!online) return "offline";
  if (!data) return "waiting";
  return data.reachable ? "available" : "unavailable";
}

export function linkToSend(link: string) {
  const u = new URL(link);
  if (
    u.protocol !== "https:" ||
    u.username ||
    u.password ||
    u.search ||
    u.hash ||
    !/(^|\/)shared\/[^/]+$/.test(u.pathname)
  )
    throw new Error("Atlas couldn’t verify the link.");
  return link;
}
