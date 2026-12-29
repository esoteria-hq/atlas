// Needs you's one list.
import { describe, expect, it } from "vitest";
import type { ApprovalCard, TaskView } from "../../src/contract/generated";
import type { Connector } from "../../src/renderer/api/connectors";
import {
  blockedConnections,
  chatWaitKind,
  needCounts,
  needsOf,
  needWords,
  yesWhen,
} from "../../src/renderer/api/needs";
import type { CardPart } from "../../src/renderer/store/chat";
import { waitingPart } from "../../src/renderer/store/approvals";
import { atlasWork } from "./fake-atlas-work";
import { FakeEngine } from "./fake-engine";
import { PRICING_DRAFT } from "./fake-execution-reviews";

const NOW = new Date(2026, 9, 17, 14, 0);
const at = (hoursAgo: number) => NOW.getTime() / 1000 - hoursAgo * 3600;

const draft = (id: string, hoursAgo: number, extra: Partial<ApprovalCard> = {}) =>
  waitingPart({ ...structuredClone(PRICING_DRAFT), id, proposed_at: at(hoursAgo), ...extra });

const chatTask = (id: string, wait: string): TaskView => ({
  id,
  session_id: `chat-${id}`,
  instruction: "Draft the Litware renewal",
  parent_id: null,
  status: "waiting",
  wait_reason: wait,
  result: "",
  stop_requested: false,
  iterations: 1,
  spent_usd: 0,
  created_at: at(1),
  updated_at: at(1),
});

describe("the one list", () => {
  it("says a draft is a yes, ready today or from an earlier day, honoring engine urgency", () => {
    expect(yesWhen({ proposed_at: at(2) }, NOW)).toBe("today");
    expect(yesWhen({ proposed_at: at(30) }, NOW)).toBe("whenever");
    expect(yesWhen({ proposed_at: at(30), urgency: "now" }, NOW)).toBe("now");
    expect(yesWhen({ proposed_at: at(30), urgency: "today" }, NOW)).toBe("today");
    expect(yesWhen({ proposed_at: at(2), urgency: "whenever" }, NOW)).toBe("today");
  });

  it("ranks urgent deadlines under Now and sorts within a bucket by highest dollars first, then recency", () => {
    const urgentOld = draft("urgent-old", 30, { urgency: "now" });
    const richOlder = draft("rich-older", 3, {
      value: {
        deal_id: "deal-1",
        amount_cents: 5_000_000,
        currency: "USD",
        book: "grow",
        basis: "Renewal",
        how: "$50,000 renewal deal",
        source: "HubSpot",
        by: "atlas",
      },
    });
    const midSave = draft("mid-save", 2, {
      value: {
        deal_id: null,
        amount_cents: 2_450_000,
        currency: "USD",
        book: "save",
        basis: "Duplicate freight credit",
        how: "Duplicate charge on card",
        source: "Ramp",
        by: "atlas",
      },
    });
    const recentNoMoney = draft("recent-no-money", 1);
    const items = needsOf({
      waiting: [recentNoMoney, midSave, richOlder, urgentOld],
      stuck: [],
      works: [],
      now: NOW,
    });
    expect(items.map((need) => [need.key, need.when])).toEqual([
      ["card:urgent-old", "now"],
      ["card:rich-older", "today"],
      ["card:mid-save", "today"],
      ["card:recent-no-money", "today"],
    ]);
  });

  it("a chat's question is an answer, a sign-in an unblock, and Atlas at work is nothing", () => {
    expect(chatWaitKind(chatTask("a", "answer"))).toBe("answer");
    expect(chatWaitKind(chatTask("b", "sign-in"))).toBe("unblock");
    expect(chatWaitKind(chatTask("c", "children"))).toBeNull();
    expect(chatWaitKind(chatTask("d", "approval"))).toBeNull();
  });

  it("lists the cards of one card group once, as that group, and a card of its own alone", () => {
    const items = needsOf({
      waiting: [
        draft("priya", 1, { group: "follow-ups" }),
        draft("sam", 2, { group: "follow-ups" }),
        draft("dana", 3, { group: "follow-ups" }),
        draft("many", 4, { group: null }),
      ],
      stuck: [],
      works: [],
      now: NOW,
    });
    expect(items.map((need) => need.key)).toEqual(["card:priya", "card:many"]);
    const [grouped] = items;
    expect(grouped?.from === "approval" && grouped.group?.map((part) => part.card.id)).toEqual([
      "priya",
      "sam",
      "dana",
    ]);
  });

  it("puts what holds Atlas up first, then today's yeses, then older ones", () => {
    const engine = new FakeEngine();
    const stuck = atlasWork(
      engine,
      "stuck",
      {
        title: "The pipeline read is stuck",
        stuck: { fix: "try_again", reason: "HubSpot timed out." },
      },
      { status: "waiting", wait_reason: "try-again" },
    );
    const items = needsOf({
      waiting: [draft("old", 30), draft("new", 1)],
      stuck: [],
      works: [stuck],
      now: NOW,
    });
    expect(items.map((need) => [need.key, need.kind, need.when])).toEqual([
      ["work:stuck", "unblock", "now"],
      ["card:new", "yes", "today"],
      ["card:old", "yes", "whenever"],
    ]);
  });

  it("a draft its own work is paused on holds Atlas up: it is under Now", () => {
    const engine = new FakeEngine();
    const parked = atlasWork(
      engine,
      "routine-run",
      { title: "Monday pipeline" },
      { status: "waiting", wait_reason: "approval" },
    );
    const items = needsOf({
      waiting: [draft("drafted", 30, { execution_id: "routine-run" })],
      stuck: [],
      works: [parked],
      now: NOW,
    });
    expect(items.map((need) => [need.key, need.when])).toEqual([["card:drafted", "now"]]);
  });

  it("a yes that failed with nothing gone is an unblock, under Now", () => {
    const failed = waitingPart({
      ...structuredClone(PRICING_DRAFT),
      id: "bounced",
      status: "failed",
      lifecycle: { status: "failed", stuck: true },
    });
    const [only] = needsOf({ waiting: [], stuck: [failed], works: [], now: NOW });
    expect(only && [only.kind, only.when]).toEqual(["unblock", "now"]);
  });
});

describe("one lost connection is one blocker", () => {
  const engine = new FakeEngine();
  const lostTile = (id: string, connector: string, name: string, account: string): Connector => ({
    id,
    name,
    monogram: name.slice(0, 2).toUpperCase(),
    shelf: "messaging",
    what: "",
    reads: "",
    status: "need",
    connect: null,
    identity: { connector, account },
  });
  const slack = lostTile("conn-slack", "slack", "Slack", "dana@northwind.io in Northwind");
  const google = lostTile("conn-google", "google", "Google", "dana@northwind.io");
  const blocker = (id: string, connector: string, connection: string) =>
    atlasWork(
      engine,
      id,
      {
        title: `${connector} stopped letting Atlas in`,
        origin: { kind: "connection", id: connection },
        stuck: {
          fix: "connect",
          reason: "It no longer accepts Atlas's sign-in.",
          connector,
        },
      },
      { status: "waiting", wait_reason: "connect" },
    );
  const failed = (id: string, extra: Partial<ApprovalCard>): CardPart => ({
    ...waitingPart({
      ...structuredClone(PRICING_DRAFT),
      id,
      account: "dana@northwind.io",
      proposed_at: at(1),
      status: "failed",
      lifecycle: { status: "failed", stuck: true },
      ...extra,
    }),
  });
  const post = failed("post", {
    kind: "slack.send",
    summary: "Slack to #deals: Globex renewal note",
    heading: "Post in #deals",
  });
  const mail = failed("mail", {
    kind: "email.send",
    summary: "Email to marcus@globex.com: notes",
    heading: "Notes for Marcus",
  });

  it("holds the failed card under its blocker: stops 1, all one fewer than the list", () => {
    const items = needsOf({
      waiting: [draft("a", 1), draft("b", 2)],
      stuck: [post],
      works: [blocker("slack-lost", "slack", "conn-slack")],
      connectors: [slack],
      now: NOW,
    });
    expect(items.map((need) => need.key)).toEqual([
      "work:slack-lost",
      "card:post",
      "card:a",
      "card:b",
    ]);
    expect(items[1]?.heldBy).toBe("work:slack-lost");
    expect(needCounts(items)).toEqual({ stops: 1, now: 1, all: items.length - 1 });
    expect([...blockedConnections(items)]).toEqual(["conn-slack"]);
  });

  it("with no blocker in the list, the failed card is a Now item of its own", () => {
    const items = needsOf({ waiting: [], stuck: [post], works: [], connectors: [slack], now: NOW });
    expect(items[0]?.heldBy).toBeUndefined();
    expect(needCounts(items)).toEqual({ stops: 1, now: 1, all: 1 });
  });

  it("two losses of different connectors are two stops, each failed card under its own", () => {
    const items = needsOf({
      waiting: [],
      stuck: [post, mail],
      works: [
        blocker("slack-lost", "slack", "conn-slack"),
        blocker("google-lost", "google", "conn-google"),
      ],
      connectors: [slack, google],
      now: NOW,
    });
    expect(needCounts(items)).toEqual({ stops: 2, now: 2, all: 2 });
    const held = Object.fromEntries(items.map((need) => [need.key, need.heldBy]));
    expect(held["card:post"]).toBe("work:slack-lost");
    expect(held["card:mail"]).toBe("work:google-lost");
    for (const [i, need] of items.entries())
      if (need.heldBy)
        expect(items[i - 1]?.key === need.heldBy || items[i - 1]?.heldBy).toBeTruthy();
  });

  it("a failed card whose connection is on is never held", () => {
    const items = needsOf({
      waiting: [
        waitingPart({
          ...post.card,
          id: "waits",
          status: "pending",
          lifecycle: { status: "pending" },
        }),
      ],
      stuck: [post],
      works: [blocker("slack-lost", "slack", "conn-slack")],
      connectors: [{ ...slack, status: "on" }],
      now: NOW,
    });
    expect(items.every((need) => !need.heldBy)).toBe(true);
  });

  it("holds a card still waiting on the lost connection, a returned one saying it didn't go", () => {
    const waits = (id: string, extra: Partial<ApprovalCard> = {}) =>
      waitingPart({
        ...post.card,
        id,
        status: "pending",
        lifecycle: { status: "pending" },
        yes_word: "Post",
        group: "slack-drafts",
        ...extra,
      });
    const items = needsOf({
      waiting: [
        waits("waits"),
        waits("returned", {
          lifecycle: {
            status: "pending",
            failed_before: { at: at(2), connection_id: "conn-slack" },
          },
        }),
        draft("a", 1),
      ],
      stuck: [],
      works: [blocker("slack-lost", "slack", "conn-slack")],
      connectors: [slack],
      now: NOW,
    });
    const held = Object.fromEntries(items.map((need) => [need.key, need.heldBy]));
    expect(held["card:waits"]).toBe("work:slack-lost");
    expect(held["card:returned"]).toBe("work:slack-lost");
    expect(items.slice(0, 3).map((need) => [need.key, need.when])).toEqual([
      ["work:slack-lost", "now"],
      ["card:returned", "now"],
      ["card:waits", "now"],
    ]);
    expect(items.every((need) => need.from !== "approval" || !need.group)).toBe(true);
    expect(needCounts(items)).toEqual({ stops: 1, now: 1, all: 2 });
    const returned = items.find((need) => need.key === "card:returned");
    expect(returned && needWords(returned).line).toBe("This didn't post.");
  });

  it("a blocker on another connection of the same connector holds nothing", () => {
    const items = needsOf({
      waiting: [],
      stuck: [post],
      works: [blocker("slack-lost", "slack", "conn-other")],
      connectors: [slack],
      now: NOW,
    });
    expect(items.every((need) => !need.heldBy)).toBe(true);
    expect(needCounts(items)).toEqual({ stops: 2, now: 2, all: 2 });
  });
});

describe("a card returned after its yes failed", () => {
  const slack: Connector = {
    id: "connection-9",
    name: "Slack",
    monogram: "SL",
    shelf: "messaging",
    what: "",
    reads: "",
    status: "on",
    connect: null,
    identity: { connector: "slack" },
  };
  it("is a yes for today, never an unblock or held, its line the reminder", () => {
    const returned = draft("post", 1, {
      kind: "slack.send",
      yes_word: "Post",
      lifecycle: { status: "pending", failed_before: { at: at(2), connection_id: "connection-9" } },
    });
    const [need] = needsOf({
      waiting: [returned],
      stuck: [],
      works: [],
      connectors: [slack],
      now: NOW,
    });
    expect(need).toMatchObject({ kind: "yes", when: "today", from: "approval" });
    expect(need?.heldBy).toBeUndefined();
    expect(need && needWords(need).line).toBe("This didn't post. Slack is back.");
  });
});

describe("engine row words", () => {
  it("uses the short engine title and known-failure explanation", () => {
    const part = draft("failed-words", 1, {
      status: "failed",
      lifecycle: {
        status: "failed",
        stuck: true,
        stopped_on: "Atlas can't post in #deals until Slack is back.",
      },
      heading: "A long card heading that stays on the opened card",
      row_title: "Post in #deals",
    });
    const [need] = needsOf({
      waiting: [],
      stuck: [part],
      works: [],
      connectors: [],
      now: NOW,
    });
    expect(need && needWords(need)).toMatchObject({
      title: "Post in #deals",
      line: "Atlas can't post in #deals until Slack is back.",
    });
  });

  it("keeps older-engine fallbacks", () => {
    const part = draft("older-words", 1, {
      status: "failed",
      lifecycle: { status: "failed", stuck: true },
      heading: "Email Priya",
    });
    const [need] = needsOf({
      waiting: [],
      stuck: [part],
      works: [],
      connectors: [],
      now: NOW,
    });
    expect(need && needWords(need)).toMatchObject({
      title: "Email Priya",
      line: "Its yes didn't go. Nothing was sent.",
    });
  });
});
