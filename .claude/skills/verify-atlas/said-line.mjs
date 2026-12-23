// What verify-atlas's `say` prints: one line for what a Compose press's words did.

/** Where words the window took went, as `sent: into <where>` says it. */
const SENT_INTO = {
  question: "the question Atlas asked",
  chat: "the open chat",
  page: "the page's ask",
  "new-chat": "a new chat",
};

/** The capsule card's countdown words for a yes or a no; a figure says itself. */
const UNDOING = { approve: "Approving", dismiss: "Dismissing" };

/** What `say`'s words did, in one line: Atlas's window's outcome and what the capsule said of it,
 * an ordinary press, the capsule's own card as it now reads, or nothing. */
export function saidLine(said) {
  switch (said.went) {
    case "window": {
      if (said.outcome.kind === "asked") {
        return `asked: ${said.notice ?? "confirming on the card; the capsule closed"}`;
      }
      const into = SENT_INTO[said.outcome.to] ?? said.outcome.to;
      if (said.following) return `sent: into ${into ?? "a new chat"}; awaiting the reply in the capsule`;
      return `${said.outcome.kind}: ${said.notice ?? `into ${into}; the capsule closed`}`;
    }
    case "press":
      return "press: ran as an ordinary Compose press";
    case "card": {
      const { summary, outcome, undo, waiting } = said.card;
      const doing =
        undo &&
        `${UNDOING[undo.decision] ?? `Setting it to ${undo.figure}`} after its Undo`;
      return `card “${summary}”: ${outcome ?? doing ?? (waiting ? "waiting" : "decided")}`;
    }
    default:
      return `nothing: ${said.notice ?? "the press stopped"}`;
  }
}
