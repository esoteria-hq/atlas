import { choice, expect, host, test } from "@anomaly/tear/mbt";
import { KEPT_MS, RequestKeys } from "../../src/shared/request-keys";

type Action = "press" | "lost" | "unreceived" | "landed" | "settled" | "expire" | "reopen";
type State = { intent: "pending" | "lost" | "retry" | "new"; reused: boolean };

function open() {
  let saved: string | null = null;
  let now = 0;
  const store = {
    read: () => saved,
    write(value: string) {
      saved = value;
    },
  };
  const windowKeys = () => new RequestKeys(store, () => now);
  const keys = windowKeys();
  const ticket = keys.keyFor("send a message", { text: "hello", session_id: "a" });
  return { keys, ticket, windowKeys, reused: false, expire: () => (now += KEPT_MS + 1) };
}

const desktop = host({
  open,
  act(app, action: Action) {
    switch (action) {
      case "press": {
        const next = app.keys.keyFor("send a message", { session_id: "a", text: "hello" });
        app.reused = next.key.value === app.ticket.key.value;
        app.ticket = next;
        break;
      }
      case "reopen":
        app.keys = app.windowKeys();
        break;
      case "expire":
        app.expire();
        break;
      default:
        app.keys[action](app.ticket);
    }
  },
});

export default test<Action, State, { desktop: typeof desktop }>({
  id: "request-keys",
  hosts: { desktop },
  state: () => ({ intent: "pending", reused: false }),
  choices({ state }) {
    if (state.intent === "new") return [choice("press")];
    if (state.intent === "retry") return [choice("press", 3), choice("reopen"), choice("expire")];
    const answer =
      state.intent === "lost"
        ? [choice("unreceived"), choice("landed")]
        : [choice("lost", 3), choice("settled")];
    return [...answer, choice("press", 2), choice("expire"), choice("reopen")];
  },
  act({ hosts, state }, action) {
    hosts.desktop.send(action);
    if (action === "press") {
      state.reused = state.intent !== "new";
      if (state.intent !== "lost") state.intent = "pending";
    }
    if (action === "expire" || action === "settled") state.intent = "new";
    if (action === "lost") state.intent = "lost";
    if (action === "unreceived" || action === "landed") state.intent = "retry";
  },
  check({ apps: { desktop }, state }) {
    expect(desktop.reused, "same key for the same intent").toEqual(state.reused);
    const lost = desktop.keys.lostKeys();
    expect(lost.length, "requests to check on reconnect").toEqual(state.intent === "lost" ? 1 : 0);
    if (lost.length)
      expect(lost[0]?.key.value === desktop.ticket.key.value, "lost key").toEqual(true);
  },
});
