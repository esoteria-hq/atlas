// How texts go, as the engine serves them to Settings › Auto-review › Texts (text_sends.read,
// text_sends.without_asking, text_sends.remove_recipient): Text anyone without asking, off until a
// test or the user turns it on, and the allowed recipients a test seeds (`allow`), listed by name;
// removing someone not allowed is refused, as the engine does.
import type { AllowedRecipient, RpcMethods, TextSends } from "../../src/contract/generated";

type Method = "text_sends.read" | "text_sends.without_asking" | "text_sends.remove_recipient";
type Handlers = {
  [M in Method]: (
    params: RpcMethods[M]["params"],
    exchange: {
      answer(result: RpcMethods[M]["result"]): void;
      refuse(error: { code: number; message: string }): void;
    },
  ) => void;
};

const INVALID_PARAMS = -32602;

export class FakeTextSends {
  withoutAsking = false;
  people: AllowedRecipient[] = [];
  /** Each allowed recipient the user removed, by handle. */
  readonly removed: string[] = [];

  /** The user pressed Always allow on a text to `name` at `handle`, and it went. */
  allow(name: string, handle: string): void {
    this.people.push({ name, handle, allowed_at: 1_791_550_000 });
  }

  private now(): TextSends {
    return {
      without_asking: this.withoutAsking,
      allowed_recipients: [...this.people].sort((a, b) => a.name.localeCompare(b.name)),
    };
  }

  readonly handlers: Handlers = {
    "text_sends.read": (_params, { answer }) => answer(this.now()),
    "text_sends.without_asking": ({ on }, { answer }) => {
      this.withoutAsking = on;
      answer(this.now());
    },
    "text_sends.remove_recipient": ({ handle }, { answer, refuse }) => {
      if (!this.people.some((each) => each.handle === handle)) {
        refuse({
          code: INVALID_PARAMS,
          message: "Atlas doesn't text that person without asking: there's nothing to remove.",
        });
        return;
      }
      this.people = this.people.filter((each) => each.handle !== handle);
      this.removed.push(handle);
      answer(this.now());
    },
  };
}
