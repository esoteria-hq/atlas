// What a Compose press's beats say of it (`desktop.beats`): never a word the user said, a window's
// title, an address or its host, highlighted text or an answer; only the app's name.

/** Where the press was, what it looked at (a picture, nothing, or why not), whether it followed
 * something up, and the app's name. */
export function pressedDetail({
  where,
  look,
  follow,
  app,
}: {
  where: "app" | "atlas";
  look: string;
  follow: boolean;
  app: string | null;
}): string {
  return `where=${where} look=${look} follow=${follow ? 1 : 0} app=${(app ?? "").slice(0, 40)}`;
}

/** How the run ended, what the capsule showed, and from release to it shown. */
export function answeredDetail({
  status,
  shown,
  ms,
}: {
  status: string;
  shown: "answer" | "card" | "questions" | "visual";
  ms: number;
}): string {
  return `${status} shown=${shown} ms=${Math.round(ms)}`;
}

export const windowDetail = (outcome: string): string => `where=atlas outcome=${outcome}`;
