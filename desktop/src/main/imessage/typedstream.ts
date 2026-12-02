// The words of a text from Messages' `attributedBody`, which Messages fills instead of `text` for most
// texts since macOS 13: an NSAttributedString archived in NeXT's typedstream format, decoded whole
// (as pytypedstream and imessage-exporter read it): its string, and the handles its runs mention
// (`__kIMMentionConfirmedMention`). A blob the decoder can't read gives the string found by
// scanning for it, mentions none, rather than nothing; U+FFFC (where a file sat) is dropped.

export interface AttributedBody {
  text: string;
  /** Handles the text @-mentions, in order, once each. */
  mentions: string[];
}

export function wordsOfAttributedBody(body: Uint8Array | null | undefined): string | null {
  return readAttributedBody(body)?.text ?? null;
}

export function readAttributedBody(body: Uint8Array | null | undefined): AttributedBody | null {
  if (!body?.length) return null;
  const bytes = Buffer.from(body.buffer, body.byteOffset, body.byteLength);
  try {
    const decoded = attributedString(new Typedstream(bytes).root());
    if (decoded) return { text: plain(decoded.text), mentions: decoded.mentions };
  } catch {
    // Read by scanning below.
  }
  const scanned = scanForString(bytes);
  return scanned === null ? null : { text: plain(scanned), mentions: [] };
}

const plain = (text: string) => text.replaceAll("￼", "");

/** An archived object: its class and its superclasses' names, and what it encoded, a group of
 * typed values at a time. */
interface Archived {
  classes: string[];
  groups: unknown[][];
}

const isArchived = (value: unknown): value is Archived =>
  typeof value === "object" && value !== null && "classes" in value && "groups" in value;

const TAG_INTEGER_2 = 0x81;
const TAG_INTEGER_4 = 0x82;
const TAG_FLOATING_POINT = 0x83;
const TAG_NEW = 0x84;
const TAG_NIL = 0x85;
const TAG_END_OF_OBJECT = 0x86;
/** Bytes 0x80–0x91 are tags; any other head names a shared string or object by its number. */
const LAST_TAG = 0x91;
/** A shared item's number is its value less this (0x92 read as a signed byte). */
const FIRST_REFERENCE = -0x6e;
const MAX_DEPTH = 64;

/** A reader of one typedstream: version 4, "streamtyped", the system version, then values. */
class Typedstream {
  private at = 0;
  private readonly strings: (Buffer | null)[] = [];
  private readonly objects: unknown[] = [];
  private depth = 0;

  constructor(private readonly bytes: Buffer) {}

  /** The archive's first value. */
  root(): unknown {
    if (this.integer(this.byte()) !== 4) throw new Error("not a typedstream");
    if (this.unshared().toString("latin1") !== "streamtyped") throw new Error("not a typedstream");
    this.integer(this.byte());
    const [first] = this.group();
    return first;
  }

  private byte(): number {
    const value = this.bytes[this.at];
    if (value === undefined) throw new Error("typedstream ended early");
    this.at += 1;
    return value;
  }

  private take(length: number): Buffer {
    if (length < 0 || this.at + length > this.bytes.length) throw new Error("bad length");
    const taken = this.bytes.subarray(this.at, this.at + length);
    this.at += length;
    return taken;
  }

  private integer(head: number): number {
    if (head === TAG_INTEGER_2) return this.take(2).readInt16LE(0);
    if (head === TAG_INTEGER_4) return this.take(4).readInt32LE(0);
    if (head >= 0x80 && head <= LAST_TAG) throw new Error(`unexpected tag ${head}`);
    return head > 0x7f ? head - 0x100 : head;
  }

  private reference(head: number): number {
    return this.integer(head) - FIRST_REFERENCE;
  }

  private unshared(): Buffer {
    return this.take(this.integer(this.byte()));
  }

  private shared(): Buffer | null {
    const head = this.byte();
    if (head === TAG_NIL) return null;
    if (head === TAG_NEW) {
      const value = this.unshared();
      this.strings.push(value);
      return value;
    }
    const value = this.strings[this.reference(head)];
    if (value === undefined) throw new Error("no such shared string");
    return value;
  }

  /** A group of typed values: its encodings, then a value for each. */
  private group(): unknown[] {
    const encodings = this.shared();
    if (!encodings) throw new Error("a group without encodings");
    return splitEncodings(encodings.toString("latin1")).map((encoding) => this.value(encoding));
  }

  private value(encoding: string): unknown {
    switch (encoding[0]) {
      case "@":
        return this.object();
      case "#":
        return this.className();
      case "+":
        return this.unshared();
      case "*":
      case "%":
      case ":":
        return this.shared();
      case "f":
      case "d":
        return this.float(encoding === "f");
      case "[":
        return this.array(encoding);
      case "{":
        return splitEncodings(encoding.slice(encoding.indexOf("=") + 1, -1)).map((field) =>
          this.value(field),
        );
      case undefined:
        throw new Error("an empty encoding");
      default:
        return this.integer(this.byte());
    }
  }

  private float(single: boolean): number {
    const head = this.byte();
    if (head !== TAG_FLOATING_POINT) return this.integer(head);
    return single ? this.take(4).readFloatLE(0) : this.take(8).readDoubleLE(0);
  }

  private array(encoding: string): unknown {
    const found = /^\[(\d+)(.+)\]$/.exec(encoding);
    if (!found?.[1] || !found[2]) throw new Error("bad array encoding");
    const count = Number(found[1]);
    if (found[2] === "c" || found[2] === "C") return this.take(count);
    return Array.from({ length: count }, () => this.value(found[2] ?? ""));
  }

  /** A class: its name, then its superclass's; the names, nearest first. */
  private className(): string[] {
    const head = this.byte();
    if (head === TAG_NIL) return [];
    if (head !== TAG_NEW) {
      const known = this.objects[this.reference(head)];
      if (!Array.isArray(known)) throw new Error("not a class");
      return known.filter((name): name is string => typeof name === "string");
    }
    const name = this.shared()?.toString("latin1") ?? "";
    this.integer(this.byte());
    const chain: string[] = [name];
    this.objects.push(chain);
    chain.push(...this.className());
    return chain;
  }

  private object(): unknown {
    const head = this.byte();
    if (head === TAG_NIL) return null;
    if (head !== TAG_NEW) return this.objects[this.reference(head)];
    if (++this.depth > MAX_DEPTH) throw new Error("typedstream nested too deep");
    const archived: Archived = { classes: [], groups: [] };
    this.objects.push(archived);
    archived.classes = this.className();
    while (this.bytes[this.at] !== TAG_END_OF_OBJECT) archived.groups.push(this.group());
    this.at += 1;
    this.depth -= 1;
    return archived;
  }
}

/** Splits "iI" or "{name=ii}@" into one encoding per value. */
function splitEncodings(encodings: string): string[] {
  const split: string[] = [];
  let at = 0;
  while (at < encodings.length) {
    let end = at + 1;
    const open = encodings[at];
    if (open === "{" || open === "[") {
      const close = open === "{" ? "}" : "]";
      let depth = 0;
      for (end = at; end < encodings.length; end++) {
        if (encodings[end] === open) depth += 1;
        else if (encodings[end] === close && --depth === 0) break;
      }
      end += 1;
    }
    split.push(encodings.slice(at, end));
    at = end;
  }
  return split;
}

const is = (value: unknown, name: string): value is Archived =>
  isArchived(value) && value.classes.includes(name);

function stringOf(value: unknown): string | null {
  if (!is(value, "NSString")) return null;
  const bytes = value.groups[0]?.[0];
  return Buffer.isBuffer(bytes) ? bytes.toString("utf8") : null;
}

function dictionaryOf(value: unknown): Map<string, unknown> {
  const entries = new Map<string, unknown>();
  if (!is(value, "NSDictionary")) return entries;
  const pairs = value.groups.slice(1).map((group) => group[0]);
  for (let at = 0; at + 1 < pairs.length; at += 2) {
    const key = stringOf(pairs[at]);
    if (key !== null) entries.set(key, pairs[at + 1]);
  }
  return entries;
}

/** An NSAttributedString's string and its runs' mentions: after the string, each run is its
 * attributes' number and length, its attributes following the first time that number comes. */
function attributedString(root: unknown): AttributedBody | null {
  if (!is(root, "NSAttributedString")) return null;
  const text = stringOf(root.groups[0]?.[0]);
  if (text === null) return null;
  const attributes: Map<string, unknown>[] = [];
  const mentions: string[] = [];
  const groups = root.groups.slice(1);
  for (let at = 0; at < groups.length; at++) {
    const [number] = groups[at] ?? [];
    if (typeof number !== "number") continue;
    if (number === attributes.length + 1) {
      at += 1;
      attributes.push(dictionaryOf(groups[at]?.[0]));
    }
    const mentioned = stringOf(attributes[number - 1]?.get("__kIMMentionConfirmedMention"));
    if (mentioned && !mentions.includes(mentioned)) mentions.push(mentioned);
  }
  return { text, mentions };
}

const NSSTRING = Buffer.from("NSString");
const STRING_MARK = 0x2b;
/** The "+" comes within a few bytes of the class name (its version and references). */
const MARK_WITHIN = 8;

/** The string after NSString's "+" and its length, as Atlas read it before decoding whole. */
function scanForString(bytes: Buffer): string | null {
  const named = bytes.indexOf(NSSTRING);
  if (named < 0) return null;
  const after = named + NSSTRING.length;
  const mark = bytes.subarray(after, after + MARK_WITHIN).indexOf(STRING_MARK);
  if (mark < 0) return null;
  const at = after + mark + 1;
  const tag = bytes[at];
  let length: { value: number; size: number } | null = null;
  if (tag !== undefined && tag < 0x80) length = { value: tag, size: 1 };
  else if (tag === 0x81 && at + 3 <= bytes.length)
    length = { value: bytes.readUInt16LE(at + 1), size: 3 };
  else if (tag === 0x82 && at + 5 <= bytes.length)
    length = { value: bytes.readUInt32LE(at + 1), size: 5 };
  if (!length) return null;
  const start = at + length.size;
  if (start + length.value > bytes.length) return null;
  return bytes.subarray(start, start + length.value).toString("utf8");
}
