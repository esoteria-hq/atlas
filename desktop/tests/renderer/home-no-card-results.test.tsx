// Work that went with no card lands on What Atlas did.
import { screen, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { TrailRecord as WireRecord } from "../../src/contract/generated";
import { WAITING } from "../../preview/world-cards";
import { FakeEngine } from "./fake-engine";
import { wireRecord } from "./fake-trail-engine";
import { openMainWindow, railTo } from "./open-main-window";

const RULE = "Send my follow-up emails without asking";
const now = () => Date.now() / 1000;
const list = () => screen.getByRole("region", { name: /^Activity: / });

function went(record: Pick<WireRecord, "id" | "text" | "by"> & Partial<WireRecord>): WireRecord {
  return wireRecord({
    kind: "did",
    at: now() - 600,
    origin: "email_draft",
    out: true,
    seen: false,
    went_without_card: true,
    ...record,
  });
}

describe("What Atlas did, for work that went with no card", () => {
  beforeEach(() => {
    vi.useFakeTimers({ toFake: ["Date"] });
    vi.setSystemTime(new Date(2026, 9, 29, 12));
  });

  it("lists every action today beside the quiet reads, the reads folded into one line", async () => {
    const engine = new FakeEngine();
    engine.trail.records = [
      ...Array.from({ length: 3 }, (_, index) =>
        wireRecord({ id: `read:${index}`, kind: "did", text: "Read a note", at: now() - index }),
      ),
      ...Array.from({ length: 5 }, (_, index) =>
        went({
          id: `result:${index}`,
          text: `Updated company ${index}`,
          at: now() - 100 - index,
          by: { kind: "auto_review", name: null },
        }),
      ),
    ];
    const { user } = await openMainWindow({ engine });
    await railTo(user, "Activity");

    await screen.findByRole("heading", { level: 1, name: "Activity" });
    expect(await within(list()).findByRole("button", { name: /^Updated company 4/ })).toBeVisible();
    expect(within(list()).getAllByRole("button", { name: /^Updated company/ })).toHaveLength(5);
    expect(within(list()).queryByRole("button", { name: /^Read a note/ })).toBeNull();
    expect(within(list()).getByRole("button", { name: /^Behind the scenes · 3/ })).toHaveAttribute(
      "aria-expanded",
      "false",
    );
    await railTo(user, /^Needs you/);
    expect(await screen.findByText(/^Done today:/)).toHaveTextContent("Done today: 5");
  });

  it("lists a send under a rule with the rule's words, and its receipt names the rule", async () => {
    const engine = new FakeEngine();
    engine.trail.records = [
      went({
        id: "card:sam",
        text: "Emailed Sam Lee: Follow-up",
        by: { kind: "rule", name: RULE },
        sent: { to: ["Sam Lee"], subject: "Follow-up", body: "Hi Sam, any news?" },
      }),
    ];
    const { user } = await openMainWindow({ engine });
    await railTo(user, "Activity");

    const row = await within(list()).findByRole("button", {
      name: /^Emailed Sam Lee: Follow-up/,
    });
    expect(row).toHaveTextContent(`Allowed by your rule “${RULE}”`);

    await user.click(row);
    const lit = screen.getByRole("button", { name: /^Emailed Sam Lee: Follow-up/, current: true });
    expect(lit).toHaveTextContent(`Allowed by your rule “${RULE}”`);
    const receipt = await screen.findByRole("article", { name: "Emailed Sam Lee: Follow-up" });
    expect(receipt).toHaveTextContent(`Authorized byAllowed by your rule “${RULE}”`);
  });

  it("says Auto Review for what Auto Review allowed, never the user's yes", async () => {
    const engine = new FakeEngine();
    engine.trail.records = [
      went({
        id: "card:acme",
        text: "Updated Acme pilot in HubSpot",
        origin: "crm",
        by: { kind: "auto_review", name: null },
      }),
    ];
    const { user } = await openMainWindow({ engine });
    await railTo(user, "Activity");

    const row = await within(list()).findByRole("button", {
      name: /^Updated Acme pilot in HubSpot/,
    });
    expect(row).toHaveTextContent("Allowed by Auto Review");
    expect(row).not.toHaveTextContent(/your yes|you allowed/i);
  });

  it("folds a saved routine and cloud computer work into Behind the scenes with clean summaries", async () => {
    const engine = new FakeEngine();
    engine.trail.records = [
      went({
        id: "reviewed:routine",
        text: "Saved the routine “Acme pricing watch”",
        origin: "routine_saved",
        out: false,
        by: { kind: "auto_review", name: null },
      }),
      went({
        id: "reviewed:clicks",
        text: "Acted on crm.test on the cloud computer",
        detail: "2 steps",
        origin: "cloud_computer",
        out: false,
        went_without_card: false,
        by: { kind: "allowed_once", name: null },
      }),
    ];
    const { user } = await openMainWindow({ engine });
    await railTo(user, "Activity");

    const behind = await within(list()).findByRole("button", { name: /^Behind the scenes · 2/ });
    expect(
      within(list()).queryByRole("button", { name: /^Acted on crm.test on the cloud computer/ }),
    ).toBeNull();
    expect(behind).toHaveAccessibleDescription(
      "Saved the routine “Acme pricing watch” · Worked on the cloud computer",
    );
    await user.click(behind);
    expect(
      within(list()).getByRole("button", { name: /^Acted on crm.test on the cloud computer/ }),
    ).toHaveTextContent("Allowed by your Allow once earlier in this request");
    expect(
      within(list()).getByRole("button", { name: /^Saved the routine “Acme pricing watch”/ }),
    ).toHaveTextContent("Allowed by Auto Review");
  });

  it("summarizes multiple folded cloud computer runs with a count", async () => {
    const engine = new FakeEngine();
    engine.trail.records = [
      went({
        id: "reviewed:clicks-1",
        text: "Acted on crm.test on the cloud computer",
        origin: "cloud_computer",
        out: false,
        went_without_card: false,
        by: { kind: "allowed_once", name: null },
      }),
      went({
        id: "reviewed:clicks-2",
        text: "Acted on app.test on the cloud computer",
        origin: "cloud_computer",
        out: false,
        went_without_card: false,
        by: { kind: "allowed_once", name: null },
      }),
    ];
    const { user } = await openMainWindow({ engine });
    await railTo(user, "Activity");

    const behind = await within(list()).findByRole("button", { name: /^Behind the scenes · 2/ });
    expect(behind).toHaveAccessibleDescription("Worked on the cloud computer 2 times");
  });

  it("says the user's yes for what they decided, and leaves out a block card, which waits in Needs you", async () => {
    const engine = new FakeEngine();
    const email = WAITING.find((card) => card.id === "c-email");
    if (!email) throw new Error("No waiting email card");
    engine.waiting({ ...structuredClone(email), auto_review_reason: "Nobody asked for this." });
    engine.trail.records = [
      went({
        id: "card:priya",
        text: "Emailed Priya Shah: Pilot terms",
        by: { kind: "yes", name: null },
        went_without_card: false,
      }),
    ];
    const { user } = await openMainWindow({ engine });
    await railTo(user, "Activity");

    const decided = await within(list()).findByRole("button", {
      name: /^Emailed Priya Shah: Pilot terms/,
    });
    expect(decided).toHaveTextContent("On your yes");
    expect(within(list()).queryByText(/Allowed by/)).toBeNull();
    expect(within(list()).queryByRole("button", { name: email.summary })).toBeNull();
    await railTo(user, /^Needs you/);
    const needs = await screen.findByRole("region", { name: "What needs you" });
    const blocked = within(needs).getByRole("region", { name: email.summary });
    expect(
      within(blocked).getByRole("heading", { name: email.heading || email.summary }),
    ).toBeVisible();
  });
});
