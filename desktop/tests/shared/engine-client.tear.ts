import { assert, choice, expect, host, test } from "@anomaly/tear/mbt";
import { EngineClient } from "../../src/shared/engine-client";
import { FakeSocket } from "../renderer/fake-socket";
import { Peer, SESSION } from "../renderer/session-peer";

type Action = "live" | "drop" | "reply";
type State = { published: number; visible: number };

const desktop = host({
  async open() {
    const peer = new Peer();
    peer.slowCatchUp = true;
    const client = new EngineClient({
      address: async () => ({ url: "ws://engine.test/ws", token: "test" }),
      random: () => 0,
      openSocket(url, protocols) {
        const socket = new FakeSocket(url, protocols, peer);
        peer.sockets.push(socket);
        return socket;
      },
    });
    const shown: number[] = [];
    const stale: string[] = [];
    client.onSession(SESSION, (event) => shown.push(event.seq));
    client.onStale((id) => stale.push(id));
    client.start();
    await client.request("session.resume", { session_id: SESSION });
    return { client, peer, shown, stale };
  },
  async act({ client, peer, shown }, action: Action) {
    if (action === "live") peer.titles("New title");
    if (action === "drop") {
      peer.socket?.lose();
      peer.says("Missed while offline");
      await Promise.resolve();
      const opened = new Promise<void>((resolve) => {
        const stop = client.onState((state) => {
          if (state !== "open") return;
          stop();
          resolve();
        });
      });
      client.checkNow();
      await opened;
      const request = peer.requests.at(-1);
      assert(request?.method === "session.events.since", "request missed events on reconnect");
      expect(request.params, "resume from last shown").toEqual({
        session_id: SESSION,
        epoch: "e1",
        last_seen: shown.length,
      });
    }
    if (action === "reply") {
      for (const answer of peer.catchUps.splice(0)) answer();
    }
  },
  close({ client }) {
    client.close();
  },
});

export default test<Action, State, { desktop: typeof desktop }>({
  id: "engine-client",
  hosts: { desktop },
  state: () => ({ published: 0, visible: 0 }),
  choices({ state }) {
    const actions = [choice("live", 2), choice("drop")];
    return state.visible < state.published ? [...actions, choice("reply", 2)] : actions;
  },
  act({ hosts, state }, action) {
    hosts.desktop.send(action);
    if (action === "live" && state.visible === state.published) state.visible++;
    if (action === "reply") state.visible = state.published;
    else state.published++;
  },
  check({ apps: { desktop }, state }) {
    expect(desktop.stale, "no reload for complete replay").toEqual([]);
    expect(desktop.shown, "once in order").toEqual(
      Array.from({ length: state.visible }, (_, index) => index + 1),
    );
  },
});
