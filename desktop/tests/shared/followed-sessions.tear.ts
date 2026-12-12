import { assert, choice, expect, host, test } from "@anomaly/tear/mbt";
import { FollowedSessions } from "../../src/shared/followed-sessions";

const sessions = ["a", "b"] as const;
type Session = (typeof sessions)[number];
type Delivery = { session: Session; seq: number };
type History = Record<Session, number[]>;

function contiguous(received: readonly number[]) {
  const prefix: number[] = [];
  while (received.includes(prefix.length + 1)) prefix.push(prefix.length + 1);
  return prefix;
}

const desktop = host({
  open() {
    const followed = new FollowedSessions();
    for (const id of sessions) followed.follow(id, "epoch", 0);
    const shown: History = { a: [], b: [] };
    return { followed, shown };
  },
  act({ followed, shown }, { session, seq }: Delivery) {
    const events = followed.take({
      type: "session.title",
      session_id: session,
      seq,
      payload: { title: String(seq) },
    });
    for (const event of events) {
      assert(event.session_id === session, "same session");
      shown[session].push(event.seq);
    }
  },
});

export default test<Delivery, History, { desktop: typeof desktop }>({
  id: "followed-sessions",
  hosts: { desktop },
  state: () => ({ a: [], b: [] }),
  choices({ state }) {
    return sessions.flatMap((session) => {
      const next = contiguous(state[session]).length + 1;
      return [
        choice({ session, seq: next }, 3),
        choice({ session, seq: next + 1 }),
        choice({ session, seq: next + 2 }),
        ...(next > 1 ? [choice({ session, seq: next - 1 })] : []),
      ];
    });
  },
  act({ hosts, state }, delivery) {
    state[delivery.session].push(delivery.seq);
    hosts.desktop.send(delivery);
  },
  check({ apps, state }) {
    for (const session of sessions) {
      expect(apps.desktop.shown[session], session).toEqual(contiguous(state[session]));
    }
  },
});
