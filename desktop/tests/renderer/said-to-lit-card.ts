// Words said over the window to a lit card, read by a stand-in for the engine's reader: the card
// and readings the spoken-verb race tests share.
import type { ComposeAppActResult } from "../../src/contract/generated";
import type { HeardOutcome } from "../../src/preload/bridge";
import { heardInAtlas } from "../../src/renderer/app/shell/heard";
import type { Actable } from "../../src/renderer/store/voice";

export const POST: Actable = {
  draft: true,
  clickOnly: false,
  yes: "Posting",
  yesWord: "Post",
  putsAside: true,
  kind: "slack.send",
  summary: "Post in #launch",
  approval: { rule: { question: "Post it in #launch?", waitMs: 30_000 }, revision: 1 },
};

export const readAs = (verb: ComposeAppActResult["verb"]): ComposeAppActResult => ({
  verb,
  phrase_ids: [],
  words: null,
  amount: null,
  currency: null,
  book: null,
});

/** `words` said with `lit` lit as the Compose key went down; `read` answers as the engine. */
export const sayToLit = (
  lit: string,
  words: string,
  read: () => Promise<ComposeAppActResult>,
): Promise<HeardOutcome> =>
  heardInAtlas(
    { words, dropped: () => false },
    {
      read,
      drafts: () => [],
      page: () => "Needs you",
      newChat: () => false,
      litAtKeyDown: () => lit,
    },
  );
