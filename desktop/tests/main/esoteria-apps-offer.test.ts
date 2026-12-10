// The signed Mac app offers the IDs of Esoteria's desktop apps it carries to the Self-hosted Atlas
// it connects to, each time main's socket opens there (connector.built_in.offer), so an Atlas on
// another computer that has none connects in one click; Esoteria's server is offered nothing, and
// an offer the Atlas refuses is a line in the desktop's log, never with an ID.
import { describe, expect, it } from "vitest";
import type { SocketConnectionState } from "../../src/shared/engine-client";
import type { Connection } from "../../src/main/connection";
import { offerEsoteriaApps } from "../../src/main/self-hosting/esoteria-apps";

const MAC_MINI: Connection = { serverUrl: "http://100.64.0.9:8700", token: "t", selfHosted: true };
const ESOTERIA: Connection = { serverUrl: "https://atlas.esoteria.ai", token: "t" };
const CARRIED = { GOOGLE_DESKTOP_CLIENT_ID: "g.apps", MS_DESKTOP_CLIENT_ID: "m-id" };

function socket(state: SocketConnectionState = "connecting", refuses = false) {
  const listeners = new Set<(state: SocketConnectionState) => void>();
  const sent: { method: string; params: unknown }[] = [];
  const logged: string[] = [];
  return {
    sent,
    logged,
    log: (line: string) => logged.push(line),
    engine: {
      state,
      onState: (listener: (state: SocketConnectionState) => void) => {
        listeners.add(listener);
        return () => listeners.delete(listener);
      },
      once: (method: "connector.built_in.offer", params: unknown) => {
        sent.push({ method, params });
        return refuses
          ? Promise.reject(new Error("MS_DESKTOP_CLIENT_ID m-id isn't an ID"))
          : Promise.resolve({ kept: [] });
      },
    },
    moves: (to: SocketConnectionState) => {
      for (const listener of listeners) listener(to);
    },
  };
}

const OFFER = {
  method: "connector.built_in.offer",
  params: {
    apps: [
      { name: "GOOGLE_DESKTOP_CLIENT_ID", value: "g.apps" },
      { name: "MS_DESKTOP_CLIENT_ID", value: "m-id" },
    ],
  },
};

describe("offering Esoteria's desktop apps to the Atlas the app connects to", () => {
  it("offers what the build carries each time the socket opens to a Self-hosted Atlas", () => {
    const { engine, sent, moves, log } = socket();
    offerEsoteriaApps({ engine, apps: CARRIED, connection: () => MAC_MINI, log });

    moves("open");
    moves("reconnecting");
    moves("open");

    expect(sent).toEqual([OFFER, OFFER]);
  });

  it("offers at once when the socket is already open", () => {
    const { engine, sent, log } = socket("open");

    offerEsoteriaApps({ engine, apps: CARRIED, connection: () => MAC_MINI, log });

    expect(sent).toEqual([OFFER]);
  });

  it("offers nothing to Esoteria's server, or from a build that carries none", () => {
    const hosted = socket();
    offerEsoteriaApps({
      engine: hosted.engine,
      log: hosted.log,
      apps: CARRIED,
      connection: () => ESOTERIA,
    });
    const none = socket();
    offerEsoteriaApps({ engine: none.engine, log: none.log, apps: {}, connection: () => MAC_MINI });

    hosted.moves("open");
    none.moves("open");

    expect([hosted.sent, none.sent]).toEqual([[], []]);
  });

  it("logs a refused offer without an ID, and offers again at the next opening", async () => {
    const { engine, sent, logged, log, moves } = socket("open", true);

    offerEsoteriaApps({ engine, apps: CARRIED, connection: () => MAC_MINI, log });
    await Promise.resolve();
    moves("open");
    await Promise.resolve();

    expect(sent).toEqual([OFFER, OFFER]);
    expect(logged).toHaveLength(2);
    for (const line of logged) {
      expect(line).not.toContain("g.apps");
      expect(line).not.toContain("m-id");
    }
  });
});
