// The engine's connector catalogue: every entry the fake engine lists is the engine's own, by its
// id.
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { isDeepStrictEqual } from "node:util";
import { describe, expect, it } from "vitest";
import * as fake from "./fake-catalogue";
import type { ConnectorEntry } from "./fake-catalogue";

const ENGINE = new Map(
  (
    JSON.parse(
      readFileSync(resolve(__dirname, "../../../tests/api/connector_catalogue.json"), "utf8"),
    ) as ConnectorEntry[]
  ).map((entry) => [entry.id as string, entry]),
);

const isEntry = (value: unknown): value is ConnectorEntry =>
  typeof value === "object" && value !== null && "id" in value && "connects_by" in value;

const FAKE = Object.entries(fake).flatMap(([name, value]) =>
  Array.isArray(value)
    ? value.filter(isEntry).map((entry) => [`${name} ${entry.id}`, entry] as const)
    : isEntry(value)
      ? [[name, value] as const]
      : [],
);

function sent(entry: ConnectorEntry): Record<string, unknown> {
  return {
    ...entry,
    admin_invite: entry.admin_invite ?? false,
    settings: entry.settings.map((setting) => ({ ...setting, secret: setting.secret ?? false })),
  };
}

describe("the fake connector catalogue", () => {
  it("lists entries", () => {
    expect(FAKE.length).toBeGreaterThan(10);
  });

  it.each(FAKE)("%s is the engine's entry", (_, entry) => {
    const engine = ENGINE.get(entry.id);
    if (!engine) throw new Error(`${entry.id}: the engine's catalogue has no entry with that id`);
    const [ours, theirs] = [sent(entry), sent(engine)];
    const fields = new Set([...Object.keys(ours), ...Object.keys(theirs)]);
    const drifted = [...fields]
      .filter((field) => !isDeepStrictEqual(ours[field], theirs[field]))
      .map(
        (field) =>
          `${entry.id} ${field}: the fake says ${JSON.stringify(ours[field])}, the engine says ${JSON.stringify(theirs[field])}`,
      );
    expect(drifted).toEqual([]);
  });
});
