// One file's text out of a zip the user dropped (LinkedIn's download); no zip64, encryption or
// other compression.

const END = 0x06054b50;
const ENTRY = 0x02014b50;
const LOCAL = 0x04034b50;

export class NotAZip extends Error {}

/** The text of the first file in the zip whose path `wanted` takes; null when none does. */
export async function textInZip(
  bytes: Uint8Array<ArrayBuffer>,
  wanted: (path: string) => boolean,
): Promise<string | null> {
  const view = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
  const end = findEnd(view);
  const entries = view.getUint16(end + 10, true);
  let at = view.getUint32(end + 16, true);
  const names = new TextDecoder();
  for (let i = 0; i < entries; i++) {
    if (at + 46 > view.byteLength || view.getUint32(at, true) !== ENTRY) throw new NotAZip();
    const method = view.getUint16(at + 10, true);
    const size = view.getUint32(at + 20, true);
    const nameLength = view.getUint16(at + 28, true);
    const skip = nameLength + view.getUint16(at + 30, true) + view.getUint16(at + 32, true);
    const local = view.getUint32(at + 42, true);
    const path = names.decode(bytes.subarray(at + 46, at + 46 + nameLength));
    at += 46 + skip;
    if (path.endsWith("/") || !wanted(path)) continue;
    if (local + 30 > view.byteLength || view.getUint32(local, true) !== LOCAL) throw new NotAZip();
    const start = local + 30 + view.getUint16(local + 26, true) + view.getUint16(local + 28, true);
    const data = bytes.subarray(start, start + size);
    if (method === 0) return new TextDecoder().decode(data);
    if (method !== 8) throw new NotAZip();
    const inflated = new Response(data).body?.pipeThrough(new DecompressionStream("deflate-raw"));
    return new Response(inflated).text();
  }
  return null;
}

// The end of central directory record sits in the last 22 bytes plus up to 64 KiB of its comment.
function findEnd(view: DataView): number {
  for (let at = view.byteLength - 22; at >= Math.max(0, view.byteLength - 22 - 65535); at--) {
    if (view.getUint32(at, true) === END) return at;
  }
  throw new NotAZip();
}
