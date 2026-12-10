// A fake of the chat pieces the engine backs one by one, behind their sources: which ones this
// Atlas backs.
import type { ChatApi } from "../../src/renderer/api/chat-engine";
import { type ChatExtras, NO_EXTRAS } from "../../src/renderer/api/chat-extras";

export const EVERY_EXTRA = Object.fromEntries(
  Object.keys(NO_EXTRAS).map((piece) => [piece, true]),
) as ChatExtras;

export class FakeChatExtras {
  extras: ChatExtras = EVERY_EXTRA;

  get sources(): Partial<ChatApi> {
    return { chatExtras: async () => this.extras };
  }
}

/** An Atlas that backs none of them. */
export const noExtras = () => {
  const fake = new FakeChatExtras();
  fake.extras = NO_EXTRAS;
  return fake;
};
