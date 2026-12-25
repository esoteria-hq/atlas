// What Atlas did's folded housekeeping and the apps Atlas watches.
import { describe, expect, it } from "vitest";
import type { SourceHealth, SourceListResult } from "../../src/contract/generated";

import { watchedApps } from "../../src/renderer/app/trail/Watching";

describe("behind the scenes, closed", () => {});

const google = (product: string, state: SourceHealth["state"]): SourceHealth => ({
  connection_id: "c-google",
  provider: "google",
  product,
  state,
  reason: "",
});
const sources = (...connections: SourceHealth[]): SourceListResult => ({
  catalogue: [
    { provider: "google", transport: "push", reason: "", products: ["Gmail", "Calendar"] },
    { provider: "hubspot", transport: "none", reason: "" },
  ],
  connections,
});
const tiles = [{ id: "c-google", connector: "google", name: "Google" }];

describe("what Atlas is watching", () => {
  it("names each product it watches, and an app by its tile where the product is the app", () => {
    const hubspot: SourceHealth = {
      connection_id: "c-hubspot",
      provider: "hubspot",
      product: "hubspot",
      state: "none",
      reason: "",
    };
    expect(
      watchedApps(sources(google("Gmail", "none"), google("Calendar", "needs_setup"), hubspot), [
        ...tiles,
        { id: "hubspot", name: "HubSpot" },
      ]),
    ).toEqual({ reading: ["Gmail", "Calendar", "HubSpot"], unreachable: [], paused: false });
  });

  it("says paused, unreachable or nothing connected, never that nothing is watched", () => {
    expect(watchedApps(sources(google("Gmail", "paused")), tiles)).toEqual({
      reading: [],
      unreachable: [],
      paused: true,
    });
    expect(
      watchedApps(sources(google("Gmail", "monitoring"), google("Calendar", "interrupted")), tiles),
    ).toEqual({ reading: ["Gmail"], unreachable: ["Calendar"], paused: false });
    expect(watchedApps(sources(), [])).toEqual({ reading: [], unreachable: [], paused: false });
  });
});
