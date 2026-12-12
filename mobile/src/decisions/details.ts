import { decodeHTML } from "entities";
import { toByteArray } from "base64-js";
import type {
  ApprovalKind,
  ApprovalDecision,
  CardFileReadResult,
  ThreadMessage,
} from "../../../desktop/src/contract/generated";

const sends = new Set<ApprovalKind>([
  "email.send",
  "slack.send",
  "browser.send",
  "imessage.send",
  "instantly.send",
]);
export const waitsForUndo = (kind: ApprovalKind, decision: ApprovalDecision) =>
  decision === "approve" && sends.has(kind) ? 5000 : 0;
export const openFirst = (messages: ThreadMessage[]) =>
  (messages.filter((m) => !m.mine && !m.draft).at(-1) ?? messages.at(-1))
    ?.message_id;

type Block = { text: string } | { uri: string; alt: string };
export function bodyOf(page: string): Block[] {
  const blocks: Block[] = [];
  const text: string[] = [];
  const flush = () => {
    const words = text
      .join("")
      .replace(/[ \t]*\n[ \t]*/g, "\n")
      .replace(/\n{3,}/g, "\n\n")
      .trim();
    if (words) blocks.push({ text: words });
    text.length = 0;
  };
  const body = page.slice(
    page.indexOf("<body>") === -1 ? 0 : page.indexOf("<body>") + 6,
  );
  let hidden = "";
  for (const match of body.matchAll(/<!--[^]*?-->|<[^<>]*>|[^<]+|</g)) {
    const raw = match[0];
    const tag = /^<\s*(\/?[a-z0-9]+)/i.exec(raw)?.[1]?.toLowerCase();
    if (hidden) {
      if (tag === "/" + hidden) hidden = "";
      continue;
    }
    if (!tag) {
      if (!raw.startsWith("<") || raw === "<") text.push(decodeHTML(raw));
      continue;
    }
    if (["style", "head", "script", "template", "title"].includes(tag)) {
      hidden = tag;
      continue;
    }
    if (tag === "img") {
      const src =
        /\ssrc\s*=\s*["'](data:image\/(?:png|jpeg|webp|gif);base64,[A-Za-z0-9+/]+=*)["']/i.exec(
          raw,
        )?.[1];
      const alt = decodeHTML(
        /\salt\s*=\s*["']([^"']*)["']/i.exec(raw)?.[1] ?? "",
      );
      if (src) {
        flush();
        blocks.push({ uri: src, alt });
      } else if (alt) text.push(alt);
    } else if (
      tag === "br" ||
      /^\/(?:p|tr|div|li|blockquote|h[1-6]|pre)$/.test(tag)
    )
      text.push("\n");
    else if (tag === "li") text.push("• ");
    else if (tag === "/td" || tag === "/th") text.push("  ");
  }
  flush();
  return blocks;
}

export async function attachedBytes(
  expected: number | null,
  read: (offset: number) => Promise<CardFileReadResult>,
  write: (piece: Uint8Array) => void,
) {
  let offset = 0;
  let size = expected;
  for (;;) {
    const part = await read(offset);
    size ??= part.size;
    const bytes = toByteArray(part.data);
    offset += bytes.length;
    if (
      part.size !== size ||
      part.next_offset !== offset ||
      offset > size ||
      part.eof !== (offset === size) ||
      (!bytes.length && !part.eof)
    )
      throw new Error(
        "The attachment changed. Open the latest card and try again.",
      );
    write(bytes);
    if (part.eof) return;
  }
}

export function hold(
  delay: number,
  send: () => void,
  count: (seconds: number) => void,
) {
  const timers: ReturnType<typeof setTimeout>[] = [];
  count(Math.ceil(delay / 1000));
  for (let ms = 1000; ms < delay; ms += 1000)
    timers.push(setTimeout(() => count(Math.ceil((delay - ms) / 1000)), ms));
  timers.push(setTimeout(send, delay));
  return () => timers.forEach(clearTimeout);
}
