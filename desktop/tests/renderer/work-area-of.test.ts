// Which area a thing belongs to (FIX-SPEC-R6 S4): each rule, and their precedence.
import { describe, expect, it } from "vitest";
import {
  areaOfAct,
  areaOfCard,
  areaOfConnector,
  areaOfFile,
  areaOfNeed,
  areaOfSuggestion,
  stoppedIn,
} from "../../src/renderer/app/work/area-of";
import {
  act,
  card,
  cardNeed,
  CONNECTORS,
  connector,
  HUBSPOT,
  SLACK,
  STRIPE,
  workNeed,
} from "./work-fixtures";

const inputs = { connectors: CONNECTORS };

describe("a card's area", () => {
  it("is the engine's when it names one, over every other rule", () => {
    const stripe = card("s", { kind: "finance.write", finance: { app: "Stripe" } as never });
    expect(areaOfCard({ ...stripe, area: "marketing" } as never, inputs)).toBe("marketing");
  });

  it("is none for an area the desktop does not know, and nothing throws", () => {
    expect(areaOfCard({ ...card("x"), area: "people" } as never, inputs)).toBeNull();
  });

  it("is Sales for a campaign's send and for a mail card in a campaign's chat", () => {
    expect(areaOfCard(card("c", { kind: "instantly.send" }), inputs)).toBe("sales");
    const mail = card("m", { session_id: "campaign-chat" });
    expect(areaOfCard(mail, inputs)).toBeNull();
    expect(areaOfCard(mail, { ...inputs, campaignSessions: new Set(["campaign-chat"]) })).toBe(
      "sales",
    );
  });

  it("is Finance for a Finance card, and for a Stripe card", () => {
    expect(areaOfCard(card("w", { kind: "finance.write" }), inputs)).toBe("finance");
    expect(areaOfCard(card("b", { kind: "finance.buy" }), inputs)).toBe("finance");
    const charge = card("t", {
      kind: "tool.action",
      tool_action: { app: "Stripe" } as never,
    });
    expect(areaOfCard(charge, inputs)).toBe("finance");
  });

  it("is Finance for a Save card with no app", () => {
    const save = card("v", { kind: "notes.append", category: "save" });
    expect(areaOfCard(save, inputs)).toBe("finance");
    expect(areaOfCard({ ...save, category: "grow" }, inputs)).toBeNull();
  });

  it("is Sales for a CRM change in HubSpot, by its app's category", () => {
    const crm = card("h", { kind: "crm.change", crm: { crm: "HubSpot" } as never });
    expect(areaOfCard(crm, inputs)).toBe("sales");
  });

  it("is none for mail, calendar and Slack with no campaign", () => {
    expect(areaOfCard(card("e"), inputs)).toBeNull();
    expect(areaOfCard(card("k", { kind: "slack.send" }), inputs)).toBeNull();
    expect(areaOfCard(card("k2", { kind: "slack.send" }), { connectors: [] })).toBeNull();
  });

  it("is none for an app the profile does not list", () => {
    const unknown = card("u", { kind: "tool.action", tool_action: { app: "Nowhere" } as never });
    expect(areaOfCard(unknown, inputs)).toBeNull();
  });
});

describe("Atlas's stuck work", () => {
  it("is in the area of the app it is stuck on", () => {
    expect(areaOfNeed(workNeed("1", "hubspot"), inputs)).toBe("sales");
    expect(areaOfNeed(workNeed("2", "slack"), inputs)).toBeNull();
    expect(areaOfNeed(workNeed("3", null), inputs)).toBeNull();
  });

  it("takes the engine's area first", () => {
    expect(areaOfNeed(workNeed("4", "slack", { area: "finance" }), inputs)).toBe("finance");
  });
});

describe("an act, a suggestion, a connector and a file", () => {
  it("places an act by its app, or by the engine's area", () => {
    expect(areaOfAct(act("card:1", { opens: { url: "https://x", app: "HubSpot" } }), inputs)).toBe(
      "sales",
    );
    expect(
      areaOfAct(act("card:2", { opens: { url: "https://x", app: "Slack" } }), inputs),
    ).toBeNull();
    expect(areaOfAct(act("card:3"), inputs)).toBeNull();
    expect(areaOfAct(act("card:4", { area: "finance" }), inputs)).toBe("finance");
    expect(areaOfAct(act("card:5", { area: "nowhere" }), inputs)).toBeNull();
  });

  it("places the routine suggestions by their ids", () => {
    expect(areaOfSuggestion("deals-gone-cold")).toBe("sales");
    expect(areaOfSuggestion("manager-one-on-one-prep")).toBe("operations");
    expect(areaOfSuggestion("unknown")).toBeNull();
  });

  it("places a connector by its business category", () => {
    expect(areaOfConnector(HUBSPOT)).toBe("sales");
    expect(areaOfConnector(STRIPE)).toBe("finance");
    expect(areaOfConnector(SLACK)).toBeNull();
    expect(areaOfConnector(connector("figma", "Figma", "docs"))).toBe("make");
  });

  it("places what Atlas made in Make", () => {
    for (const kind of ["image", "office", "canvas", "video", "pdf", "doc"])
      expect(areaOfFile({ kind })).toBe("make");
    expect(areaOfFile({ kind: "markdown" })).toBeNull();
  });
});

describe("the rail's pause mark", () => {
  it("counts what Atlas is stopped on in an area, never a held card or a yes", () => {
    const needs = [
      workNeed("1", "hubspot"),
      workNeed("2", "hubspot"),
      cardNeed(card("a", { kind: "crm.change", crm: { crm: "HubSpot" } as never }), "today"),
      { ...workNeed("3", "hubspot"), heldBy: "work:1" } as never,
    ];
    expect(stoppedIn("sales", needs, inputs)).toBe(2);
    expect(stoppedIn("finance", needs, inputs)).toBe(0);
  });
});
