import { toByteArray } from "base64-js";
import type {
  ArtifactReadResult,
  DocumentKind,
} from "../../desktop/src/contract/generated";

export function matches(
  query: string,
  ...values: (string | null | undefined)[]
) {
  const text = values.join(" ").toLocaleLowerCase();
  return query
    .trim()
    .toLocaleLowerCase()
    .split(/\s+/)
    .every((word) => text.includes(word));
}
export function category(kind: DocumentKind) {
  return kind === "pre" || kind === "post" ? "meeting" : kind;
}
export function safeName(input: string) {
  const name = input
    .split(/[/\\]/)
    .pop()
    ?.replace(/[\x00-\x1f:%]/g, "_")
    .trim();
  return name && !/^\.+$/.test(name) ? name : "Atlas file";
}
export async function readFileParts(
  read: (offset: number) => Promise<ArtifactReadResult>,
  write: (piece: Uint8Array) => void,
) {
  let offset = 0;
  let part = await read(offset);
  const { size, digest, name } = part;
  for (;;) {
    const bytes = toByteArray(part.data);
    offset += bytes.length;
    if (
      part.digest !== digest ||
      part.size !== size ||
      part.next_offset !== offset ||
      offset > size ||
      (!bytes.length && !part.eof) ||
      part.eof !== (offset === size)
    )
      throw new Error("This file changed during download. Try again.");
    write(bytes);
    if (part.eof) return name;
    part = await read(offset);
  }
}
export const when = (seconds: number) =>
  new Date(seconds * 1000).toLocaleDateString(undefined, {
    month: "short",
    day: "numeric",
    hour: "numeric",
    minute: "2-digit",
  });
