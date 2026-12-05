// The signed Mac app offers the IDs of Esoteria's desktop apps it carries to the Self-hosted Atlas
// it connects to, each time main's socket opens there (connector.built_in.offer), so an Atlas on
// another computer that has none connects in one click; Esoteria's server is offered nothing.
import { describe, expect, it } from "vitest";
import type { ConnectionState } from "../../src/shared/engine-client";
import type { Connection } from "../../src/main/connection";
import { offerEsoteriaApps } from "../../src/main/self-hosting/esoteria-apps";

const MAC_MINI: Connection = { serverUrl: "http://100.64.0.9:8700", token: "t", selfHosted: true };
const ESOTERIA: Connection = { serverUrl: "https://atlas.esoteria.ai", token: "t" };
const CARRIED = { GOOGLE_DESKTOP_CLIENT_ID: "g.apps", MS_DESKTOP_CLIENT_ID: "m-id" };

function socket(state: ConnectionState = "connecting") {
  const listeners = new Set<(state: ConnectionState) => void>();
  const sent: { method: string; params: unknown }[] = [];
  return {
    sent,
    engine: {
      state,
      onState: (listener: (state: ConnectionState) => void) => {
        listeners.add(listener);
        return () => listeners.delete(listener);
      },
      once: (method: "connector.built_in.offer", params: unknown) => {
        sent.push({ method, params });
        return Promise.resolve({ kept: [] });
      },
    },
    moves: (to: ConnectionState) => {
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
    const { engine, sent, moves } = socket();
    offerEsoteriaApps(engine, CARRIED, () => MAC_MINI);

    moves("open");
    moves("reconnecting");
    moves("open");

    expect(sent).toEqual([OFFER, OFFER]);
  });

  it("offers at once when the socket is already open", () => {
    const { engine, sent } = socket("open");

    offerEsoteriaApps(engine, CARRIED, () => MAC_MINI);

    expect(sent).toEqual([OFFER]);
  });

  it("offers nothing to Esoteria's server, or from a build that carries none", () => {
    const hosted = socket();
    offerEsoteriaApps(hosted.engine, CARRIED, () => ESOTERIA);
    const none = socket();
    offerEsoteriaApps(none.engine, {}, () => MAC_MINI);

    hosted.moves("open");
    none.moves("open");

    expect([hosted.sent, none.sent]).toEqual([[], []]);
  });
});
