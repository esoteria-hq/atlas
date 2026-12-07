// Who holds a chat's light, rule by rule: the newest waiting thing as it arrives, a card the user
// aims at since, a group they pick until they aim again.
import { describe, expect, it } from "vitest";
import { type LightMoves, lightOwner } from "../../src/renderer/api/card-groups";

const WAITING = {
  newest: { kind: "group" as const, id: "follow-ups" },
  singles: ["card-ana", "card-sam"],
  groups: ["follow-ups"],
};

const still = (over: Partial<LightMoves> = {}): LightMoves => ({
  target: "card-ana",
  aims: 4,
  arrival: { target: "card-ana", aims: 4 },
  picked: null,
  ...over,
});

describe("a chat's light", () => {
  it("is the newest waiting thing while the user has moved nothing since it arrived", () => {
    expect(lightOwner(WAITING, still())).toEqual(WAITING.newest);
    expect(
      lightOwner(WAITING, still({ target: null, arrival: { target: null, aims: 4 } })),
    ).toEqual(WAITING.newest);
  });

  it("goes to a waiting card the user aimed at since", () => {
    expect(lightOwner(WAITING, still({ target: "card-sam" }))).toEqual({
      kind: "card",
      id: "card-sam",
    });
  });

  it("goes to the card aimed at before the arrival when the user aims at it again", () => {
    expect(lightOwner(WAITING, still({ aims: 5 }))).toEqual({ kind: "card", id: "card-ana" });
  });

  it("stays with the newest when the aim is on a card that waits no more", () => {
    expect(lightOwner(WAITING, still({ target: "card-sent", aims: 5 }))).toEqual(WAITING.newest);
  });

  it("is a picked group's until the user aims at anything", () => {
    const newest = { kind: "card" as const, id: "card-sam" };
    const picked = { group: "follow-ups", at: "card-ana", aims: 4 };
    expect(lightOwner({ ...WAITING, newest }, still({ picked }))).toEqual({
      kind: "group",
      id: "follow-ups",
    });
    expect(lightOwner({ ...WAITING, newest }, still({ picked, aims: 5 }))).toEqual({
      kind: "card",
      id: "card-ana",
    });
    expect(lightOwner({ ...WAITING, newest }, still({ picked, target: "card-sam" }))).toEqual(
      newest,
    );
  });

  it("leaves a picked group that waits no more", () => {
    const newest = { kind: "card" as const, id: "card-sam" };
    const picked = { group: "follow-ups", at: "card-ana", aims: 4 };
    expect(lightOwner({ ...WAITING, newest, groups: [] }, still({ picked }))).toEqual(newest);
  });
});
