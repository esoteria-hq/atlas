// A Result opened on Home: Today's output's Did row opened in place, the Result under it (what
// went, what let it go, its money and its way to the app), from home-todays-output.test.tsx's world.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { eventually } from "./eventually";
import { act, screen, within } from "@testing-library/react";
import { focusManager } from "@tanstack/react-query";
import { routineRun } from "./fake-atlas-work";
import { FakeEngine } from "./fake-engine";
import { openMainWindow, actOf } from "./open-main-window";
import type { TrailRecord } from "../../src/renderer/api/trail";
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
  afterEach(() => vi.useRealTimers());

  it("shows what went under its row, saying nothing the row says, no time, and marks it seen", async () => {
    const engine = new FakeEngine();
    engine.trail.records = [priya()];
    const { user } = await openMainWindow({ engine, served: { meetings: "engine" } });

    const card = await openResult(user, PRIYA_TEXT);
    // The row says what it is, what let it go and its tag; the body under it says none again
    // (docs/adr/2026-11-06-cards-say-each-thing-once.md).
    const row = screen.getByRole("button", { name: actOf(PRIYA_TEXT) });
    expect(row).toHaveTextContent(`Allowed by your rule “${RULE}”`);
    expect(row).toHaveTextContent("$48,000 Grow");
    expect(card).not.toHaveTextContent(PRIYA_TEXT);
    // The figure's own working is folded under Details (R131): nothing in sight says it again.
    for (const shown of within(card).queryAllByText(/\$48,000/)) expect(shown).not.toBeVisible();
    expect(card.querySelector("[data-card-state]")).toBeNull();
    // The body shows no time.
    expect(card).not.toHaveTextContent("11:54 am");
    expect(card).toHaveTextContent("To Priya Shah <priya@acme.com>");
    expect(card).toHaveTextContent("Subject Acme pilot: security review notes");
    expect(card).toHaveTextContent("Hi Priya, here are the notes from Tuesday's security review.");
    await eventually(() => expect(engine.trail.read).toContain("card:priya"));

    // Seen, it stays in Today's output the next time Home reads it, lighter (R104): Today
    // counts what Atlas produced today, seen or not.
    await user.click(within(card).getByRole("button", { name: "Open the record" }));
    await screen.findByRole("heading", { level: 1, name: "What Atlas did" });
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
    // The user looks at another app and comes back: Home reads its list again, which no longer
    // lists the Result now it is seen.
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
      problem: "Gmail said the address bounced.",
      stuck: true,
    };
    await act(async () => engine.publish(stuck.session_id, "approval.request", { card: stuck }));
    await screen.findByRole("region", { name: "Stopping Atlas" });

    const row = within(await output()).getByRole("button", { name: actOf(PRIYA_TEXT) });
    expect(await openedUnder(row)).toHaveTextContent("Subject Acme pilot: security review notes");
    expect(row).toHaveFocus();
  });

  it.each([
    // R174: open under its row, the rule's box says it went by the rule; the row quotes it.
    [{ kind: "rule", name: RULE }, "Edit rule", true],
    [{ kind: "auto_review", name: null }, "Auto Review", true],
    [
      { kind: "always_allow", name: "vivek@esoteria.ai" },
      "Always allow on vivek@esoteria.ai",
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
      expect(box).toHaveTextContent(said);
      expect(within(box).queryByRole("button", { name: "Edit rule" }) !== null).toBe(
        by.kind === "rule",
      );
      expect(within(card).queryByRole("button", { name: "Ask me first next time" }) !== null).toBe(
        asks,
      );
    },
  );

  // R174 (H4, the re-walk verdict): a rule is quoted once in an open Result, in its head line,
  // marked as the user's content there too; the box says it went by the rule and offers Edit rule.
  it("quotes the rule once, in the head line, marked as content (R174)", async () => {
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
    // Once on screen: in the row's line, never again in what opened under it.
    expect(card).not.toHaveTextContent(RULE);
    expect(row.textContent?.split(RULE).length).toBe(2);
  });

  it("says the user asked for it, with nothing about going without asking", async () => {
    const engine = new FakeEngine();
    engine.trail.records = [{ ...priya(), by: { kind: "asked", name: null } }];
    const { user } = await openMainWindow({ engine, served: { meetings: "engine" } });

    const card = await openResult(user, PRIYA_TEXT);
    expect(within(card).getByRole("region", { name: "You asked for this" })).toBeVisible();
    expect(card).not.toHaveTextContent(/without asking/i);
    expect(within(card).queryByRole("button", { name: "Ask me first next time" })).toBeNull();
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

  // Home's opened Result shows no top line (its row says what it is); the Result's card, drawn
  // without `bare`, still names its kind with its app.
  it("names a Result's kind with its app on its card's top line, and the kind alone when no app is known", () => {
    const record = (from: string, opens?: TrailRecord["opens"]): TrailRecord => ({
      id: from,
      kind: "did",
      at: null,
      text: "",
      from,
      opens,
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

  it("keys Ask me first next time at the left, Open the record, and Open in its app last", async () => {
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
        .slice(-3),
    ).toEqual(["Ask me first next time", "Open the record", "Open in Gmail"]);
    await user.click(within(card).getByRole("button", { name: "Open in Gmail" }));
    expect(opened).toEqual(["https://mail.google.com/mail/u/0/#sent/abc"]);

    await user.click(within(card).getByRole("button", { name: "Open the record" }));
    await screen.findByRole("heading", { level: 1, name: "What Atlas did" });
    expect(
      await screen.findByRole("button", { name: new RegExp(`^${PRIYA_TEXT}`), current: true }),
    ).toBeVisible();
  });

  it("with no link in its app, has no Open in key", async () => {
    const engine = new FakeEngine();
    engine.trail.records = [{ ...priya(), opens: null }];
    const { user } = await openMainWindow({ engine, served: { meetings: "engine" } });

    const card = await openResult(user, PRIYA_TEXT);
    expect(within(card).queryByRole("button", { name: /^Open in/ })).toBeNull();
    expect(within(card).getByRole("button", { name: "Open the record" })).toBeVisible();
  });

  it("Ask me first next time saves an Ask first rule naming the action and recipient, with Undo", async () => {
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
    await user.click(
      await screen.findByRole("button", { name: "Undo: Atlas will ask you first next time" }),
    );
    await eventually(() => expect(engine.autoReview.rules).toEqual([]));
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
