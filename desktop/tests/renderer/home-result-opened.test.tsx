// A Result opened on Home: Today's output's Did row opened in place.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { eventually } from "./eventually";
import { act, screen, within } from "@testing-library/react";
import { focusManager } from "@tanstack/react-query";
import { routineRun } from "./fake-atlas-work";
import { FakeEngine } from "./fake-engine";
import { openMainWindow, actOf, statuses } from "./open-main-window";
import type { TrailEntry } from "../../src/renderer/api/trail";
import { clearUndo, runUndo } from "../../src/renderer/store/undo";
import { WAITING } from "../../preview/world-cards";
import { resultTopLine } from "../../src/renderer/app/home/result-words";
import {
  RULE,
  minutesAgo,
  output,
  openResult,
  openedUnder,
  PRIYA_TEXT,
  priya,
} from "./home-today-world";

const STUCK_EMAIL = (() => {
  const email = WAITING.find((one) => one.kind === "email.send");
  if (!email) throw new Error("The preview world has an email draft");
  return email;
})();

describe("a Result opened on Home", () => {
  beforeEach(() => {
    vi.useFakeTimers({ toFake: ["Date"] });
    vi.setSystemTime(new Date(2026, 10, 4, 12));
  });
  afterEach(() => {
    vi.useRealTimers();
    clearUndo();
  });

  it("shows what went under its row, saying nothing the row says, no time, and marks it seen", async () => {
    const engine = new FakeEngine();
    engine.trail.records = [priya()];
    const { user } = await openMainWindow({ engine, served: { meetings: "engine" } });

    const card = await openResult(user, PRIYA_TEXT);
    // Each thing is said once (docs/adr/2026-11-06-cards-say-each-thing-once.md): the row, never
    // the body under it.
    const row = screen.getByRole("button", { name: actOf(PRIYA_TEXT) });
    expect(row).toHaveTextContent(`Allowed by your rule “${RULE}”`);
    expect(row).toHaveTextContent("$48,000 Grow");
    expect(card).not.toHaveTextContent(PRIYA_TEXT);
    for (const shown of within(card).queryAllByText(/\$48,000/)) expect(shown).not.toBeVisible();
    expect(card.querySelector("[data-card-state]")).toBeNull();
    expect(card).not.toHaveTextContent("11:54 am");
    expect(card).toHaveTextContent("To Priya Shah <priya@acme.com>");
    expect(card).toHaveTextContent("Subject Acme pilot: security review notes");
    expect(card).toHaveTextContent("Hi Priya, here are the notes from Tuesday's security review.");
    await eventually(() => expect(engine.trail.read).toContain("card:priya"));

    expect(within(card).queryByRole("button", { name: "Open the record" })).toBeNull();
    await user.click(within(await output()).getByRole("button", { name: "All" }));
    await screen.findByRole("heading", { level: 1, name: "Activity" });
    vi.setSystemTime(new Date(2026, 10, 4, 12, 1));
    await user.click(screen.getByRole("button", { name: "Home" }));
    await screen.findByRole("textbox", { name: "Ask Atlas" });
    await eventually(() =>
      expect(
        within(screen.getByRole("button", { name: actOf(PRIYA_TEXT) })).getByText(PRIYA_TEXT),
      ).toHaveClass("font-normal"),
    );
  });

  it("stays open while the user reads it, though Home reads its list again meanwhile", async () => {
    const engine = new FakeEngine();
    engine.trail.records = [priya()];
    const { user } = await openMainWindow({ engine, served: { meetings: "engine" } });

    const card = await openResult(user, PRIYA_TEXT);
    await eventually(() => expect(engine.trail.read).toContain("card:priya"));
    const reads = engine.calls.filter((method) => method === "trail.list").length;
    vi.setSystemTime(new Date(2026, 10, 4, 12, 1));
    act(() => {
      focusManager.setFocused(false);
      focusManager.setFocused(true);
    });
    await eventually(() =>
      expect(engine.calls.filter((method) => method === "trail.list").length).toBeGreaterThan(
        reads,
      ),
    );

    expect(card).toBeVisible();
    expect(card).toHaveTextContent("Subject Acme pilot: security review notes");
    act(() => focusManager.setFocused(undefined));
  });

  it("stays open and keeps focus when something comes to stop Atlas", async () => {
    const engine = new FakeEngine();
    engine.trail.records = [priya()];
    const { user } = await openMainWindow({ engine, served: { meetings: "engine" } });

    await openResult(user, PRIYA_TEXT);
    await eventually(() => expect(engine.trail.read).toContain("card:priya"));
    expect(within(await output()).getByRole("button", { name: actOf(PRIYA_TEXT) })).toHaveFocus();

    const stuck = {
      ...structuredClone(STUCK_EMAIL),
      id: "card-stuck",
      proposed_at: Date.now() / 1000 - 600,
      status: "failed" as const,
      lifecycle: {
        status: "failed" as const,
        problem: "Gmail said the address bounced.",
        stuck: true,
      },
    };
    await act(async () => engine.publish(stuck.session_id, "approval.request", { card: stuck }));
    await screen.findByRole("region", { name: "Needs you" });

    const row = within(await output()).getByRole("button", { name: actOf(PRIYA_TEXT) });
    expect(await openedUnder(row)).toHaveTextContent("Subject Acme pilot: security review notes");
    expect(row).toHaveFocus();
  });

  it.each([
    [{ kind: "rule", name: RULE }, "Edit rule", true],
    [{ kind: "auto_review", name: null }, null, true],
    [
      { kind: "always_allow", name: "rowan@example.com" },
      "Always allow on rowan@example.com",
      true,
    ],
  ] as const)(
    "says what let it go without asking (%o) and offers Ask me first",
    async (by, said, asks) => {
      const engine = new FakeEngine();
      engine.autoReview.seed(RULE, "allow_automatically");
      engine.trail.records = [{ ...priya(), by: { ...by } }];
      const { user } = await openMainWindow({ engine, served: { meetings: "engine" } });

      const card = await openResult(user, PRIYA_TEXT);
      const box = within(card).getByRole("region", {
        name: by.kind === "rule" ? "Went without asking, by your rule." : "Went without asking",
      });
      if (said) expect(box).toHaveTextContent(said);
      else expect(box).toHaveTextContent(/^Went without asking$/);
      expect(box).not.toHaveTextContent(/Auto Review/i);
      expect(within(box).queryByRole("button", { name: "Edit rule" }) !== null).toBe(
        by.kind === "rule",
      );
      expect(within(card).queryByRole("button", { name: "Ask me first next time" }) !== null).toBe(
        asks,
      );
    },
  );

  it("quotes the rule once, in the head line, marked as content", async () => {
    const engine = new FakeEngine();
    engine.autoReview.seed(RULE, "allow_automatically");
    engine.trail.records = [priya()];
    const { user } = await openMainWindow({ engine, served: { meetings: "engine" } });

    const card = await openResult(user, PRIYA_TEXT);
    const row = screen.getByRole("button", { name: actOf(PRIYA_TEXT) });
    const quoted = [...row.querySelectorAll("[data-content]")].map((each) => each.textContent);
    expect(quoted).toEqual([`“${RULE}”`]);
    const box = within(card).getByRole("region", { name: "Went without asking, by your rule." });
    expect(within(box).getByRole("button", { name: "Edit rule" })).toBeVisible();
    expect(card).not.toHaveTextContent(RULE);
    expect(row.textContent?.split(RULE).length).toBe(2);
  });

  it("says the user asked for it, with nothing about going without asking and no footer buttons without a link", async () => {
    const engine = new FakeEngine();
    engine.trail.records = [{ ...priya(), by: { kind: "asked", name: null }, opens: null }];
    const { user } = await openMainWindow({ engine, served: { meetings: "engine" } });

    const card = await openResult(user, PRIYA_TEXT);
    expect(within(card).getByRole("region", { name: "You asked for this" })).toBeVisible();
    expect(card).not.toHaveTextContent(/without asking/i);
    expect(within(card).queryByRole("button", { name: "Ask me first next time" })).toBeNull();
    expect(within(card).queryByRole("button", { name: "Open the record" })).toBeNull();
    expect(within(card).queryByRole("button", { name: /^Open in/ })).toBeNull();
  });

  it("offers no Edit rule when Settings has no rule in those words", async () => {
    const engine = new FakeEngine();
    engine.autoReview.seed("Send Globex follow-ups without asking", "allow_automatically");
    engine.trail.records = [priya()];
    const { user } = await openMainWindow({ engine, served: { meetings: "engine" } });

    const card = await openResult(user, PRIYA_TEXT);
    const box = within(card).getByRole("region", { name: "Went without asking, by your rule." });
    expect(within(box).queryByRole("button", { name: "Edit rule" })).toBeNull();
  });

  it("names a Result's kind with its app on its card's top line, and the kind alone when no app is known", () => {
    const record = (
      from: string,
      opens?: NonNullable<TrailEntry["receipt"]>["opens"],
    ): TrailEntry => ({
      id: from,
      kind: "did",
      at: null,
      text: "",
      display: { from },
      ...(opens ? { receipt: { opens } } : {}),
    });
    expect(resultTopLine(record("slack"))).toBe("Message · Slack");
    expect(resultTopLine(record("email_draft"))).toBe("Email");
    expect(
      resultTopLine(record("email_draft", { url: "https://mail.google.com", app: "Gmail" })),
    ).toBe("Email · Gmail");
  });

  it("Edit rule opens Settings at the rule that let it go", async () => {
    const engine = new FakeEngine();
    engine.autoReview.seed(RULE, "allow_automatically");
    engine.trail.records = [priya()];
    const { user } = await openMainWindow({ engine, served: { meetings: "engine" } });

    const card = await openResult(user, PRIYA_TEXT);
    await user.click(within(card).getByRole("button", { name: "Edit rule" }));

    const section = await screen.findByRole("region", { name: "Auto-review" });
    const rule = await within(section).findByRole("textbox", { name: "Rule" });
    expect(rule).toHaveValue(RULE);
    expect(rule).toHaveFocus();
  });

  it("keys Ask me first next time at the left and Open in its app last, with no Open the record", async () => {
    const engine = new FakeEngine();
    engine.trail.records = [priya()];
    const opened: string[] = [];
    const { user } = await openMainWindow({
      engine,
      served: { meetings: "engine" },
      bridge: { links: { open: (url) => opened.push(url), openDriveFile: () => undefined } },
    });

    const card = await openResult(user, PRIYA_TEXT);
    expect(
      within(card)
        .getAllByRole("button")
        .map((key) => key.textContent)
        .slice(-2),
    ).toEqual(["Ask me first next time", "Open in Gmail"]);
    expect(within(card).queryByRole("button", { name: "Open the record" })).toBeNull();
    await user.click(within(card).getByRole("button", { name: "Open in Gmail" }));
    expect(opened).toEqual(["https://mail.google.com/mail/u/0/#sent/abc"]);
  });

  it("with no link in its app, has no Open in or Open the record key", async () => {
    const engine = new FakeEngine();
    engine.trail.records = [{ ...priya(), opens: null }];
    const { user } = await openMainWindow({ engine, served: { meetings: "engine" } });

    const card = await openResult(user, PRIYA_TEXT);
    expect(within(card).queryByRole("button", { name: /^Open in/ })).toBeNull();
    expect(within(card).queryByRole("button", { name: "Open the record" })).toBeNull();
    expect(within(card).getByRole("button", { name: "Ask me first next time" })).toBeVisible();
  });

  it("Ask me first next time saves an Ask first rule naming the action and recipient, with silent ⌘Z Undo", async () => {
    const engine = new FakeEngine();
    engine.trail.records = [{ ...priya(), by: { kind: "auto_review", name: null } }];
    const { user } = await openMainWindow({ engine, served: { meetings: "engine" } });

    const card = await openResult(user, PRIYA_TEXT);
    await user.click(within(card).getByRole("button", { name: "Ask me first next time" }));
    await eventually(() =>
      expect(engine.autoReview.rules.map(({ text, kind }) => ({ text, kind }))).toEqual([
        { text: "Ask me before emailing Priya Shah <priya@acme.com>.", kind: "ask_first" },
      ]),
    );
    await eventually(() => expect(statuses()).toContain("Atlas will ask you first next time."));
    expect(screen.queryByRole("button", { name: /^Undo/ })).toBeNull();
    await act(() => runUndo());
    await eventually(() => expect(engine.autoReview.rules).toEqual([]));
    expect(within(card).getByRole("button", { name: "Ask me first next time" })).toBeEnabled();
  });

  it("is one open at a time with a Finding", async () => {
    const engine = new FakeEngine();
    routineRun(engine, "wingtip-run", "Hiring signals", {
      title: "Wingtip is hiring 40 sales reps", // allow-word: rep
      communication: "Wingtip's careers page lists 40 sales roles.",
      scheduled_at: minutesAgo(2),
    });
    engine.trail.records = [priya()];
    const { user } = await openMainWindow({ engine, served: { meetings: "engine" } });

    const region = await output();
    await openResult(user, PRIYA_TEXT);
    const finding = within(region).getByRole("button", {
      name: actOf("Wingtip is hiring 40 sales reps"), // allow-word: rep
    });
    await user.click(finding);
    expect(await openedUnder(finding)).toBeVisible();
    expect(within(region).getByRole("button", { name: actOf(PRIYA_TEXT) })).toHaveAttribute(
      "aria-expanded",
      "false",
    );
    expect(region.querySelectorAll("[data-open-row]")).toHaveLength(1);
  });
});
