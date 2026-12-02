// Writes a text's attributedBody as Messages archives one, for tests: an NSMutableAttributedString in
// NeXT's typedstream format (version 4, "streamtyped", system version 1000), its string an
// NSMutableString, each run its attributes' number and length, and each new set of attributes an
// NSDictionary of NSString keys to NSNumber or NSString values.

const TAG_INTEGER_2 = 0x81;
const TAG_INTEGER_4 = 0x82;
const TAG_NEW = 0x84;
const TAG_NIL = 0x85;
const TAG_END_OF_OBJECT = 0x86;
const FIRST_REFERENCE = -0x6e;

export interface Run {
  text: string;
  /** Messages' message part, and the handle a mention names. */
  attributes: { part: number; mention?: string };
}

class Writer {
  private readonly out: number[] = [];
  private readonly strings: string[] = [];
  private readonly objects: string[] = [];

  bytes(): Buffer {
    return Buffer.from(this.out);
  }

  raw(bytes: Iterable<number>): void {
    this.out.push(...bytes);
  }

  integer(value: number): void {
    if (value >= -0x80 && value <= 0x7f && !(value >= -0x80 && value <= -0x6f)) {
      this.out.push(value & 0xff);
    } else if (value >= -0x8000 && value <= 0x7fff) {
      const two = Buffer.alloc(2);
      two.writeInt16LE(value);
      this.raw([TAG_INTEGER_2, ...two]);
    } else {
      const four = Buffer.alloc(4);
      four.writeInt32LE(value);
      this.raw([TAG_INTEGER_4, ...four]);
    }
  }

  unshared(bytes: Buffer): void {
    this.integer(bytes.length);
    this.raw(bytes);
  }

  shared(value: string): void {
    const known = this.strings.indexOf(value);
    if (known >= 0) return this.integer(known + FIRST_REFERENCE);
    this.strings.push(value);
    this.out.push(TAG_NEW);
    this.unshared(Buffer.from(value, "latin1"));
  }

  /** A class and its superclasses, nearest first. */
  className(chain: string[]): void {
    const [name, ...rest] = chain;
    if (name === undefined) return void this.out.push(TAG_NIL);
    const known = this.objects.indexOf(`class ${name}`);
    if (known >= 0) return this.integer(known + FIRST_REFERENCE);
    this.out.push(TAG_NEW);
    this.shared(name);
    this.integer(0);
    this.objects.push(`class ${name}`);
    this.className(rest);
  }

  object(chain: string[], contents: () => void): void {
    this.out.push(TAG_NEW);
    this.objects.push("object");
    this.className(chain);
    contents();
    this.out.push(TAG_END_OF_OBJECT);
  }

  string(value: string): void {
    this.shared("@");
    this.object(["NSMutableString", "NSString", "NSObject"], () => {
      this.shared("+");
      this.unshared(Buffer.from(value, "utf8"));
    });
  }

  number(value: number): void {
    this.shared("@");
    this.object(["NSNumber", "NSValue", "NSObject"], () => {
      this.shared("*");
      this.shared("q");
      this.shared("q");
      this.integer(value);
    });
  }
}

/** The archived NSMutableAttributedString of `runs`, as Messages keeps it in attributedBody. */
export function archivedText(runs: Run[]): Buffer {
  const out = new Writer();
  out.raw([4]);
  out.unshared(Buffer.from("streamtyped", "latin1"));
  out.integer(1000);
  out.shared("@");
  out.object(["NSMutableAttributedString", "NSAttributedString", "NSObject"], () => {
    out.string(runs.map((run) => run.text).join(""));
    const seen: string[] = [];
    for (const run of runs) {
      const key = JSON.stringify(run.attributes);
      const known = seen.indexOf(key);
      out.shared("iI");
      out.integer(known >= 0 ? known + 1 : seen.length + 1);
      out.integer(run.text.length);
      if (known >= 0) continue;
      seen.push(key);
      out.shared("@");
      out.object(["NSDictionary", "NSObject"], () => {
        const entries = Object.entries(run.attributes);
        out.shared("i");
        out.integer(entries.length);
        for (const [name, value] of entries) {
          out.string(
            name === "part" ? "__kIMMessagePartAttributeName" : "__kIMMentionConfirmedMention",
          );
          if (typeof value === "number") out.number(value);
          else out.string(value);
        }
      });
    }
  });
  return out.bytes();
}
