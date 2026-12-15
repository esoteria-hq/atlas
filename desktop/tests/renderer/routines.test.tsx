// Routines through the main window; Suggested for you is routines-suggested.test.tsx's.
import { act, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { phrasesSaid } from "../../src/renderer/store/say";
import type { RoutineSuggestion, RoutineToSave } from "../../src/renderer/api/routines";
import { connector, FakeConnectors } from "./fake-connectors";
import { FakeDocuments } from "./fake-documents";
import { FakeEngine } from "./fake-engine";
import { FakeRoutines } from "./fake-routines";
import { FakeTrail, unfoldTrail } from "./fake-trail";
import { openMainWindow, railTo, searchTo, statuses } from "./open-main-window";
import {
  NOW,
  MEETING_PREP,
  TEMPLATES,
  at,
  routine,
  MARKET,
  COLD,
  BUILT_INS,
  PIPELINE,
  openRoutines,
  openNewRoutine,
  goOffline,
  yours,
  rowOf,
  sayBox,
  sayRoutine,
} from "./routines-world";

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(NOW);
});
afterEach(() => vi.useRealTimers());

describe("Routines", () => {
  it("says in one line how many of the user's routines run and which runs next", async () => {
    await openRoutines();
    await screen.findByRole("region", { name: "Your routines" });
    expect(
      screen.getByText("1 of your routines running · next is Monday market read, Mon 7:00 am"),
    ).toBeInTheDocument();
  });

  it("with none of the user's own, the line says what Atlas's own and its suggestions offer", async () => {
    await openRoutines(new FakeRoutines([...BUILT_INS], [PIPELINE]));
    expect(
      await screen.findByText(
        "Nothing of yours yet. Atlas's own three are on, and it found 1 routine worth adding.",
      ),
    ).toBeInTheDocument();
    expect(within(yours()).getByText(/^A routine is something Atlas does for you/)).toBeVisible();
  });

  it("lists the user's routines as rows: when each runs and next, its area, and its last run", async () => {
    await openRoutines(
      new FakeRoutines([{ ...MARKET, display: { area: "sales" } }, COLD, ...BUILT_INS]),
    );
    const market = await screen.findByRole("button", { name: "Monday market read" });
    const row = rowOf("Monday market read");
    expect(within(row).getByText("Every Monday at 7 am · next Mon 7:00 am")).toBeVisible();
    expect(within(row).getByText("Last run Mon 7:02 am · Wrote the market page")).toBeVisible();
    expect(within(row).getByText("Sales")).toBeVisible();
    expect(market).toHaveAccessibleDescription(
      /Reads the six market sources and writes the market page\..*next Mon 7:00 am.*Last run Mon 7:02 am/,
    );
    const cold = rowOf("Deals gone cold");
    expect(within(cold).getByText("Every Friday at 4 pm · off")).toBeVisible();
    expect(within(cold).getByText("Off: reads nothing until you switch it on")).toBeVisible();
    expect(within(cold).getByRole("button", { name: "Deals gone cold" })).toHaveClass("text-ink-3");
    expect(within(cold).queryByRole("button", { name: "Run Deals gone cold now" })).toBeNull();
    expect(within(cold).getByRole("switch", { name: "Deals gone cold" })).toBeInTheDocument();
    expect(
      within(cold).getByRole("button", { name: "More for Deals gone cold" }),
    ).toBeInTheDocument();
  });

  it("Run now on a routine's row runs it", async () => {
    const routines = new FakeRoutines([MARKET, ...BUILT_INS]);
    const { user } = await openRoutines(routines);
    await user.click(
      await within(rowOf("Monday market read")).findByRole("button", {
        name: "Run Monday market read now",
      }),
    );
    await waitFor(() =>
      expect(statuses()).toContain("Running Monday market read now. Its result appears on Home."),
    );
    expect(routines.calls).toEqual(["run own-market"]);
  });

  it("a stuck routine says why and offers its one fix, in place of when it runs next", async () => {
    const stuck = routine({
      id: "own-pipeline",
      name: "Pipeline review",
      cadence: "every Monday at 9 am",
      next: at(12, 9),
      runs: [{ at: at(5, 9), status: "ran", output: { said: "" } }],
      stuck: { reason: "HubSpot refused Atlas's sign-in.", fix: "connect", connector: "hubspot" },
    });
    const hubspot = connector({ id: "hubspot", name: "HubSpot", shelf: "crm", status: "need" });
    await openRoutines(
      new FakeRoutines([stuck, MARKET, ...BUILT_INS]),
      new FakeConnectors([hubspot]).sources,
    );
    const row = rowOf("Pipeline review");
    expect(within(row).getByText("Stuck")).toBeVisible();
    expect(within(row).getByText("Every Monday at 9 am")).toBeVisible();
    expect(row).not.toHaveTextContent(/Last run Mon|next Mon/);
    expect(within(row).getByText("Stuck: HubSpot refused Atlas's sign-in.")).toBeVisible();
    expect(await within(row).findByRole("button", { name: "Reconnect HubSpot" })).toBeVisible();
    expect(within(row).queryByRole("button", { name: "Run Pipeline review now" })).toBeNull();
  });

  it("a stuck routine's question takes the user's answer, and Try again fixes one that failed", async () => {
    const asking = routine({
      id: "own-kofi",
      name: "Kofi reply watch",
      stuck: {
        reason: "You have two Gmail accounts connected.",
        fix: "answer",
        question: "Which of your two Gmail accounts should I watch?",
      },
    });
    const failing = routine({
      id: "own-pipeline",
      name: "Pipeline review",
      stuck: { reason: "HubSpot didn't answer.", fix: "try_again" },
    });
    const routines = new FakeRoutines([asking, failing, ...BUILT_INS]);
    const { user } = await openRoutines(routines);

    const kofi = rowOf("Kofi reply watch");
    await user.type(
      within(kofi).getByRole("textbox", {
        name: "Which of your two Gmail accounts should I watch?",
      }),
      "The work one",
    );
    await user.click(within(kofi).getByRole("button", { name: "Answer" }));
    await user.click(within(rowOf("Pipeline review")).getByRole("button", { name: "Try again" }));

    await waitFor(() =>
      expect(routines.calls).toEqual(
        expect.arrayContaining(["answer own-kofi The work one", "fix own-pipeline"]),
      ),
    );
    await waitFor(() => expect(within(rowOf("Pipeline review")).queryByText(/^Stuck:/)).toBeNull());
  });

  it("each routine is on or off by its switch, never a send", async () => {
    const routines = new FakeRoutines([MARKET, COLD, ...BUILT_INS]);
    const { user } = await openRoutines(routines);
    await screen.findByRole("button", { name: "Monday market read" });
    const market = within(rowOf("Monday market read")).getByRole("switch", {
      name: "Monday market read",
    });
    expect(market).toHaveAttribute("aria-checked", "true");
    expect(
      within(rowOf("Deals gone cold")).getByRole("switch", { name: "Deals gone cold" }),
    ).toHaveAttribute("aria-checked", "false");

    await user.click(market);
    await waitFor(() =>
      expect(
        within(rowOf("Monday market read")).getByRole("switch", { name: "Monday market read" }),
      ).toHaveAttribute("aria-checked", "false"),
    );
    expect(routines.calls).toEqual(["off own-market"]);
  });

  it("a change Atlas couldn't confirm puts the switch back and says so", async () => {
    const refused = async () => {
      throw new Error("Atlas can't be reached");
    };
    const { user } = await openRoutines(undefined, { setRoutineOn: refused });
    await screen.findByRole("button", { name: "Monday market read" });
    const mode = () =>
      within(rowOf("Monday market read")).getByRole("switch", { name: "Monday market read" });
    await user.click(mode());
    await waitFor(() =>
      expect(statuses()).toContain(
        "Atlas could not confirm that change. Check the row before retrying.",
      ),
    );
    expect(mode()).toHaveAttribute("aria-checked", "true");
  });

  it("Atlas's own each have their switch, when they run, their last run and Latest", async () => {
    const waiting = routine({
      id: "pre",
      name: "Pre-meeting brief",
      display: { icon: "cal" },
      builtIn: true,
      cadence: "the day before a first outside meeting",
      runs: [
        {
          at: at(9, 8),
          status: "skipped",
          skip: { reason: "waitsOnTool", tool: "a calendar", shelf: "calendar" },
        },
      ],
    });
    const routines = new FakeRoutines([MARKET, ...BUILT_INS, waiting]);
    const { user } = await openRoutines(routines);
    const own = await screen.findByRole("region", { name: "Atlas's own" });
    expect(
      within(own)
        .getAllByRole("switch")
        .map((each) => each.getAttribute("aria-label")),
    ).toEqual([
      "Morning brief",
      "Inbox replies",
      "Quiet-thread follow-up",
      "Commitment tracker",
      "Pre-meeting brief",
    ]);
    const brief = within(own).getByText("Morning brief").closest("li");
    if (!brief) throw new Error("no Morning brief row");
    expect(within(brief).getByText("Every morning")).toBeVisible();
    expect(
      within(brief).getByText("Last run today 7:02 am · 3 waiting for your yes"),
    ).toBeVisible();
    const follow = within(own).getByText("Quiet-thread follow-up").closest("li");
    if (!follow) throw new Error("no follow-up row");
    expect(within(follow).getByText("Off")).toBeVisible();
    await user.click(within(own).getByRole("switch", { name: "Quiet-thread follow-up" }));
    await waitFor(() => expect(routines.calls).toEqual(["draft follow"]));
    expect(within(own).queryByRole("button", { name: "Latest: Commitment tracker" })).toBeNull();
    await user.click(
      within(own).getByRole("button", { name: "Connect a calendar for the pre-meeting brief" }),
    );
    expect(await screen.findByRole("heading", { level: 1, name: "Connectors" })).toBeVisible();
  });

  it("Latest opens a brief's runs, and Open the brief opens the brief it wrote", async () => {
    const runs = [
      {
        at: at(9, 12, 56),
        status: "ran" as const,
        output: { said: "Morning brief" },
        refs: { taskId: "brief-now", documentId: "doc-now" },
      },
      {
        at: at(9, 6),
        status: "ran" as const,
        output: { said: "Morning brief" },
        refs: { taskId: "brief-six" },
      },
    ];
    const routines = new FakeRoutines(
      BUILT_INS.map((r) => (r.id === "brief" ? { ...r, runs } : r)),
    );
    const documents = new FakeDocuments(
      [{ id: "doc-now", kind: "morning", title: "Your Friday brief" }],
      NOW,
    );
    const { user } = await openRoutines(routines, documents.sources);
    await user.click(await screen.findByRole("button", { name: "Latest: Morning brief" }));
    const sheet = screen.getByRole("dialog", { name: "Morning brief" });
    await user.click(
      within(sheet).getAllByRole("button", { name: "Open the brief" })[0] as HTMLElement,
    );
    expect(
      await screen.findByRole("heading", { level: 1, name: "Your Friday brief" }),
    ).toBeInTheDocument();
  });

  it("an unrun brief names where it lands on Home", async () => {
    const routines = new FakeRoutines(BUILT_INS.map((r) => ({ ...r, runs: [] })));
    const { user } = await openRoutines(routines);
    await user.click(await screen.findByRole("button", { name: "Latest: Morning brief" }));
    const sheet = screen.getByRole("dialog", { name: "Morning brief" });
    expect(within(sheet).getByText("Hasn't run yet")).toBeInTheDocument();
    expect(within(sheet).getByText("Each brief lands on Home, under Today.")).toBeInTheDocument();
  });

  it("What routines can read names the connected apps, and Connect more opens Connectors", async () => {
    const engine = new FakeEngine();
    engine.handlers["source.list"] = (_params, { answer }) =>
      answer({
        catalogue: [
          { provider: "google", transport: "push", reason: "", products: ["Gmail", "Calendar"] },
        ],
        connections: [
          {
            connection_id: "g",
            provider: "google",
            product: "Gmail",
            state: "monitoring",
            reason: "",
          },
          {
            connection_id: "g",
            provider: "google",
            product: "Calendar",
            state: "monitoring",
            reason: "",
          },
        ],
      });
    const { user } = await openRoutines(undefined, {}, engine);
    const reads = await screen.findByRole("region", { name: "What routines can read" });
    expect(await within(reads).findByText("Gmail")).toBeVisible();
    expect(within(reads).getByText("Calendar")).toBeVisible();
    await user.click(within(reads).getByRole("button", { name: "Connect more" }));
    expect(await screen.findByRole("heading", { level: 1, name: "Connectors" })).toBeVisible();
  });

  it("with no app connected, What routines can read says so", async () => {
    await openRoutines();
    const reads = await screen.findByRole("region", { name: "What routines can read" });
    expect(within(reads).getByText("No apps connected yet.")).toBeVisible();
  });

  it("a sentence typed in the box opens New routine on it, and Create adds it", async () => {
    const routines = new FakeRoutines([MARKET, ...BUILT_INS]);
    const { user } = await openRoutines(routines);
    await screen.findByRole("button", { name: "Monday market read" });
    expect(sayBox()).toHaveAttribute(
      "placeholder",
      "Tell Atlas what to do, and when: “Every Friday at 4, send me the week's pipeline”",
    );
    await user.type(sayBox(), "Every Friday at 4, list the deals that went quiet");
    await user.click(sayRoutine());
    const sheet = await screen.findByRole("dialog", { name: "New routine" });
    expect(
      within(sheet).getByRole("textbox", { name: "What should Atlas do, and when?" }),
    ).toHaveValue("Every Friday at 4, list the deals that went quiet");
    expect(await within(sheet).findByRole("textbox", { name: "Routine name" })).toHaveValue(
      "Deals gone quiet",
    );
    expect(within(sheet).getByText("Every Friday at 4 pm")).toBeInTheDocument();
    expect(within(sheet).getByText("The deals that went quiet this week.")).toBeVisible();
    expect(within(sheet).queryByText("list the deals that went quiet")).toBeNull();
    expect(routines.readings).toEqual(["Every Friday at 4, list the deals that went quiet"]);

    await user.click(within(sheet).getByRole("button", { name: "Create routine" }));
    await waitFor(() => expect(statuses()).toContain("Added Deals gone quiet.Undo"));
    expect(routines.calls).toEqual(["save new Deals gone quiet: every Friday at 4 pm"]);
    expect(rowOf("Deals gone quiet")).toBeInTheDocument();
  });

  it("sent empty with Enter, the box opens New routine on Describe it, with a uniform plain + and no send button at rest", async () => {
    const { user } = await openRoutines(new FakeRoutines([...BUILT_INS]));
    await screen.findByRole("region", { name: "Atlas's own" });
    const form = sayBox().closest("form") as HTMLFormElement;
    const plus = within(form).getByRole("button", { name: "Start from a template" });
    expect(plus).toHaveClass("btn-faint", "btn-icon");
    expect(plus).not.toHaveClass("btn-quiet", "btn-icon-lg");
    expect(within(form).queryByRole("button", { name: "Make the routine" })).toBeNull();

    await openNewRoutine(user);
    const sheet = await screen.findByRole("dialog", { name: "New routine" });
    expect(within(sheet).getByRole("tab", { name: "Describe it" })).toHaveAttribute(
      "aria-selected",
      "true",
    );
    expect(
      within(sheet).getByRole("textbox", { name: "What should Atlas do, and when?" }),
    ).toHaveValue("");
    expect(within(sheet).getByRole("tab", { name: "Templates" })).toBeInTheDocument();
  });

  it("the + key lists every template Atlas has; one picked opens New routine on it under its own name", async () => {
    const routines = new FakeRoutines([MARKET, ...BUILT_INS], [], TEMPLATES);
    routines.read = () => ({
      name: "Weekday meeting briefs",
      description: "Today’s meetings",
      task: "Brief me on today’s meetings",
      trigger: { kind: "schedule", cron: "0 8 * * 1-5" },
      scheduleSaid: "Every weekday at 8 am",
    });
    const { user } = await openRoutines(routines);
    expect(sayBox().closest("[data-ui-anchor]")).toHaveAttribute("data-ui-anchor", "templates");
    await user.click(screen.getByRole("button", { name: "Start from a template" }));
    const menu = await screen.findByRole("menu", { name: "Start from a template" });
    expect(within(menu).getAllByRole("menuitem")).toHaveLength(TEMPLATES.length);
    await user.click(within(menu).getByRole("menuitem", { name: /^Meeting prep/ }));
    const sheet = await screen.findByRole("dialog", { name: "New routine" });
    const name = await within(sheet).findByRole("textbox", { name: "Routine name" });
    expect(name).toHaveValue("Meeting prep");
    await user.type(name, " for clients");
    expect(within(sheet).getByText("Every weekday at 8 am")).toBeInTheDocument();
    await user.click(within(sheet).getByRole("button", { name: "Create routine" }));
    await waitFor(() =>
      expect(routines.calls).toEqual(["save new Meeting prep for clients: every weekday at 8 am"]),
    );
    expect(routines.readings).toEqual([MEETING_PREP]);
  });

  it("the four Start from chips are the first templates, each opening New routine on it", async () => {
    const routines = new FakeRoutines([MARKET, ...BUILT_INS], [], TEMPLATES);
    const { user } = await openRoutines(routines);
    await screen.findByRole("button", { name: "Monday market read" });
    for (const template of TEMPLATES.slice(0, 4))
      expect(screen.getByRole("button", { name: template.name })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: TEMPLATES[4]?.name ?? "" })).toBeNull();
    await user.click(screen.getByRole("button", { name: "Week ahead" }));
    const sheet = await screen.findByRole("dialog", { name: "New routine" });
    expect(
      within(sheet).getByRole("textbox", { name: "What should Atlas do, and when?" }),
    ).toHaveValue(TEMPLATES.find((t) => t.name === "Week ahead")?.sentence);
  });

  it("ideas are the templates that fit the user's apps, not yet theirs or suggested, each with what it uses", async () => {
    const replies = routine({ id: "own-replies", name: "Replies I owe" });
    const prep: RoutineSuggestion = { ...PIPELINE, id: "meeting-prep", name: "Meeting prep" };
    const { user } = await openRoutines(
      new FakeRoutines([replies, ...BUILT_INS], [prep], TEMPLATES),
    );
    const ideas = await screen.findByRole("region", { name: "Ideas that fit your apps" });
    expect(
      within(ideas)
        .getAllByRole("listitem")
        .map((item) => item.querySelector(".font-medium")?.textContent),
    ).toEqual(["Week ahead", "Customer check-ins", "Overnight prospecting", "Account news"]);
    expect(within(ideas).getByRole("button", { name: /^Week ahead/ })).toHaveTextContent(
      "Uses Calendar, Gmail",
    );
    expect(within(ideas).getByRole("button", { name: /^Account news/ })).not.toHaveTextContent(
      "Uses",
    );
    await user.click(within(ideas).getByRole("button", { name: /^Customer check-ins/ }));
    expect(await screen.findByRole("dialog", { name: "New routine" })).toBeInTheDocument();
    await user.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Cancel" }));
    await user.click(within(ideas).getByRole("button", { name: "All 10" }));
    expect(await screen.findByRole("menu", { name: "Start from a template" })).toBeVisible();
  });

  it("leaves Meeting prep out of the ideas while the pre-meeting brief does its work, and keeps it behind +", async () => {
    const pre = routine({ id: "brief:pre", name: "Pre-meeting brief", builtIn: true });
    const templates = TEMPLATES.map((t) =>
      t.id === "meeting-prep" ? { ...t, doneBy: "brief:pre" } : t,
    );
    const { user } = await openRoutines(
      new FakeRoutines([MARKET, pre, ...BUILT_INS], [], templates),
    );
    const ideas = await screen.findByRole("region", { name: "Ideas that fit your apps" });
    expect(within(ideas).queryByRole("button", { name: /^Meeting prep/ })).toBeNull();
    await user.click(screen.getByRole("button", { name: "Start from a template" }));
    const menu = await screen.findByRole("menu", { name: "Start from a template" });
    expect(within(menu).getByRole("menuitem", { name: /^Meeting prep/ })).toBeVisible();
    await user.keyboard("{Escape}");

    await user.click(screen.getByRole("switch", { name: "Pre-meeting brief" }));

    expect(await within(ideas).findByRole("button", { name: /^Meeting prep/ })).toBeVisible();
  });

  it("a template Atlas suggests says what Atlas saw in New routine's Templates", async () => {
    const replies: RoutineSuggestion = {
      id: "replies-i-owe",
      name: "Replies I owe",
      what: "lists who is waiting on your reply and what you promised, with a draft for each",
      cadence: "every weekday at 8 am",
      evidence: "Dana Whitfield and Omar Reyes are waiting on your reply.",
      subjects: [{ name: "Dana Whitfield", page: "people/dana-whitfield.md" }],
      figure: { book: "grow", amount_cents: 4_800_000, currency: "USD" },
    };
    const { user } = await openRoutines(
      new FakeRoutines([MARKET, ...BUILT_INS], [replies], TEMPLATES),
    );
    await openNewRoutine(user);
    const sheet = await screen.findByRole("dialog", { name: "New routine" });
    await user.click(within(sheet).getByRole("tab", { name: "Templates" }));
    const list = within(sheet).getByRole("list", { name: "Templates" });
    const owed = within(list).getByRole("button", { name: /^Replies I owe/ });
    expect(owed).toHaveTextContent("Dana Whitfield and Omar Reyes are waiting on your reply.");
    expect(within(list).getByRole("button", { name: /^Meeting prep/ })).toHaveTextContent(
      "Weekdays at 8 am, a brief on each meeting with people outside your company.",
    );
  });

  it("each ⋯ runs it now, edits it, or deletes it after asking, with Undo", async () => {
    const routines = new FakeRoutines([MARKET, COLD, ...BUILT_INS]);
    const { user } = await openRoutines(routines);
    await user.click(await screen.findByRole("button", { name: "More for Monday market read" }));
    expect(screen.getAllByRole("menuitem").map((item) => item.textContent)).toEqual([
      "Edit",
      "Run now",
      "Mute",
      "Delete",
    ]);
    await user.click(screen.getByRole("menuitem", { name: "Run now" }));
    await waitFor(() =>
      expect(statuses()).toContain("Running Monday market read now. Its result appears on Home."),
    );

    await user.click(screen.getByRole("button", { name: "More for Monday market read" }));
    await user.click(screen.getByRole("menuitem", { name: "Delete" }));
    const ask = screen.getByRole("alertdialog", { name: "Delete this routine?" });
    expect(ask).toHaveTextContent(
      "“Monday market read” stops now. What it already made stays where it is.",
    );
    await user.click(within(ask).getByRole("button", { name: "Delete routine" }));
    await waitFor(() => expect(statuses()).toContain("Deleted Monday market read.Undo"));
    await waitFor(() => expect(within(yours()).queryByText("Monday market read")).toBeNull());

    await user.click(screen.getByRole("button", { name: "Undo: Deleted Monday market read" }));
    expect(await within(yours()).findByText("Monday market read")).toBeInTheDocument();
    expect(routines.calls).toEqual(["run own-market", "delete own-market", "restore own-market"]);
  });

  it("a routine that is off offers no Run now", async () => {
    const { user } = await openRoutines();
    await user.click(await screen.findByRole("button", { name: "More for Deals gone cold" }));
    expect(screen.getAllByRole("menuitem").map((item) => item.textContent)).toEqual([
      "Edit",
      "Delete",
    ]);
  });

  it("Edit starts from what the routine does in the user's words, reads it against the saved routine and keeps its name", async () => {
    const routines = new FakeRoutines([MARKET, ...BUILT_INS]);
    const { user } = await openRoutines(routines);
    await user.click(await screen.findByRole("button", { name: "More for Monday market read" }));
    await user.click(screen.getByRole("menuitem", { name: "Edit" }));
    const sheet = await screen.findByRole("dialog", { name: "Edit routine" });
    expect(within(sheet).queryByRole("tab")).toBeNull();
    expect(
      within(sheet).getByRole("textbox", { name: "What should Atlas do, and when?" }),
    ).toHaveValue("Every Monday at 7 am, reads the six market sources and writes the market page.");
    expect(await within(sheet).findByRole("textbox", { name: "Routine name" })).toHaveValue(
      "Monday market read",
    );
    expect(routines.readings).toEqual([
      "own-market: Every Monday at 7 am, reads the six market sources and writes the market page.",
    ]);
    await user.click(within(sheet).getByRole("button", { name: "Save changes" }));
    await waitFor(() => expect(statuses()).toContain("Saved Monday market read."));
    expect(routines.calls).toEqual(["save own-market Monday market read: every Friday at 4 pm"]);
  });

  it("Edit includes the saved end date in the words Atlas reads", async () => {
    const routines = new FakeRoutines([
      { ...MARKET, schedule: { endsAt: new Date(2026, 9, 31, 17, 30).getTime() / 1000 } },
    ]);
    const { user } = await openRoutines(routines);
    await user.click(await screen.findByRole("button", { name: "More for Monday market read" }));
    await user.click(screen.getByRole("menuitem", { name: "Edit" }));
    const sheet = await screen.findByRole("dialog", { name: "Edit routine" });
    expect(
      within(sheet).getByRole("textbox", { name: "What should Atlas do, and when?" }),
    ).toHaveValue(
      "Every Monday at 7 am, reads the six market sources and writes the market page. Stop on October 31, 2026 at 5:30 PM.",
    );
  });

  it("Edit can remove a routine's end date", async () => {
    const routines = new FakeRoutines([
      { ...MARKET, schedule: { endsAt: Date.UTC(2026, 9, 31) / 1000 } },
    ]);
    routines.read = () => ({
      name: MARKET.name,
      description: MARKET.does,
      task: "Read the market sources indefinitely",
      trigger: { kind: "schedule", cron: "0 7 * * 1" },
      scheduleSaid: "Every Monday at 7 am",
      endsAt: null,
    });
    const saveRoutine = vi.fn<(draft: RoutineToSave) => Promise<null>>().mockResolvedValue(null);
    const { user } = await openRoutines(routines, { saveRoutine });
    await user.click(await screen.findByRole("button", { name: "More for Monday market read" }));
    await user.click(screen.getByRole("menuitem", { name: "Edit" }));
    const sheet = await screen.findByRole("dialog", { name: "Edit routine" });
    const sentence = within(sheet).getByRole("textbox", {
      name: "What should Atlas do, and when?",
    });
    await user.clear(sentence);
    await user.type(sentence, "Every Monday at 7 am, read the market sources indefinitely");
    const save = within(sheet).getByRole("button", { name: "Save changes" });
    await waitFor(() => expect(save).toBeEnabled());
    expect(within(sheet).getByText("When you stop it")).toBeInTheDocument();
    await user.click(save);
    await waitFor(() =>
      expect(saveRoutine).toHaveBeenCalledWith(expect.objectContaining({ endsAt: null })),
    );
  });

  it("a routine's name opens its panel: what it does, how often, next and its end, its runs, and its keys", async () => {
    const routines = new FakeRoutines([MARKET, COLD, ...BUILT_INS]);
    const { user } = await openRoutines(routines);
    await user.click(await within(yours()).findByRole("button", { name: "Monday market read" }));
    const sheet = screen.getByRole("dialog", { name: "Monday market read" });
    expect(
      within(sheet).getByText("Reads the six market sources and writes the market page."),
    ).toBeInTheDocument();
    expect(within(sheet).getByText("Every Monday at 7 am")).toBeInTheDocument();
    expect(within(sheet).getByText("Mon 7:00 am")).toBeInTheDocument();
    expect(within(sheet).getByText("When you stop it")).toBeInTheDocument();
    const runs = within(sheet).getByRole("list", { name: "Recent runs" });
    expect(within(runs).getByText("Wrote the market page")).toBeInTheDocument();
    expect(within(runs).getByText("Monday, 7:02 am")).toBeInTheDocument();
    expect(within(runs).queryByRole("button")).toBeNull();
    for (const key of ["Run it now", "Edit", "Pause", "Delete"])
      expect(within(sheet).getByRole("button", { name: key })).toBeEnabled();
    await user.click(within(sheet).getByRole("button", { name: "Pause" }));
    await waitFor(() => expect(routines.calls).toEqual(["off own-market"]));
  });

  it("an off routine's runs offer Resume instead of Run it now", async () => {
    const routines = new FakeRoutines([MARKET, COLD, ...BUILT_INS]);
    const { user } = await openRoutines(routines);
    await user.click(await within(yours()).findByRole("button", { name: "Deals gone cold" }));
    const sheet = screen.getByRole("dialog", { name: "Deals gone cold" });
    expect(within(sheet).getByText("Hasn't run yet")).toBeInTheDocument();
    expect(within(sheet).queryByRole("button", { name: "Run it now" })).toBeNull();
    expect(within(sheet).queryByRole("button", { name: "Pause" })).toBeNull();
    await user.click(within(sheet).getByRole("button", { name: "Resume" }));
    await waitFor(() => expect(routines.calls).toEqual(["draft own-cold"]));
  });

  it("says when a run is already going", async () => {
    const routines = new FakeRoutines([MARKET, ...BUILT_INS]);
    routines.runAnswer = "running";
    const { user } = await openRoutines(routines, {});
    await user.click(await screen.findByRole("button", { name: "More for Monday market read" }));
    await user.click(screen.getByRole("menuitem", { name: "Run now" }));
    await waitFor(() => expect(statuses()).toContain("Monday market read is already running."));
  });

  it("the example phrases name the user's own routines and stay said, never printed", async () => {
    const routines = new FakeRoutines([MARKET, COLD, ...BUILT_INS]);
    const { say } = await openRoutines(routines);
    await screen.findByRole("button", { name: "Monday market read" });
    expect(phrasesSaid("Turn on Deals gone cold")).toHaveLength(1);
    expect(phrasesSaid("Run Monday market read now")).toHaveLength(1);
    expect(phrasesSaid("What did my routines find this week?")).toHaveLength(0);

    expect((await say("Run Monday market read now")).kind).toBe("acted");
    await waitFor(() => expect(routines.calls).toEqual(["run own-market"]));
  });

  it("says when Atlas can't read the routines, which keep running as they were set", async () => {
    const routines = new FakeRoutines([MARKET, ...BUILT_INS]);
    routines.failing = true;
    const { user } = await openRoutines(routines);
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Atlas couldn't read your routines. Nothing was changed.",
    );
    routines.failing = false;
    await user.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByRole("button", { name: "Monday market read" })).toBeInTheDocument();
  });

  it("a routine that is running says so on its row", async () => {
    await openRoutines(new FakeRoutines([{ ...MARKET, running: true }, ...BUILT_INS]));
    await screen.findByRole("button", { name: "Monday market read" });
    expect(within(rowOf("Monday market read")).getByText("Running now")).toBeInTheDocument();
  });

  it("Keep it goes back to the routine's runs", async () => {
    const routines = new FakeRoutines([MARKET, ...BUILT_INS]);
    const { user } = await openRoutines(routines);
    await user.click(await within(yours()).findByRole("button", { name: "Monday market read" }));
    await user.click(screen.getByRole("button", { name: "Delete" }));
    await user.click(screen.getByRole("button", { name: "Keep it" }));
    expect(await screen.findByRole("dialog", { name: "Monday market read" })).toBeInTheDocument();
    expect(routines.calls).toEqual([]);
  });

  it("says when Atlas couldn't start a run", async () => {
    const refused = async () => {
      throw new Error("Atlas can't be reached");
    };
    const { user } = await openRoutines(undefined, { runRoutine: refused });
    await user.click(await screen.findByRole("button", { name: "More for Monday market read" }));
    await user.click(screen.getByRole("menuitem", { name: "Run now" }));
    await waitFor(() =>
      expect(statuses()).toContain("Atlas couldn't start Monday market read. Try again."),
    );
  });

  it("while Atlas hasn't answered, nothing can be changed or saved", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    vi.setSystemTime(NOW);
    const engine = new FakeEngine();
    const { user } = await openRoutines(undefined, {}, engine);
    await screen.findByRole("button", { name: "Monday market read" });
    await goOffline(engine);

    await user.click(within(yours()).getByRole("button", { name: "Monday market read" }));
    const sheet = screen.getByRole("dialog", { name: "Monday market read" });
    for (const key of ["Edit", "Run it now", "Pause", "Delete"])
      expect(within(sheet).getByRole("button", { name: key })).toBeDisabled();
    await user.click(within(sheet).getByRole("button", { name: "Close" }));

    await user.click(screen.getByRole("button", { name: "Meeting prep" }));
    const drawer = await screen.findByRole("dialog", { name: "New routine" });
    expect(within(drawer).getByRole("button", { name: "Create routine" })).toBeDisabled();
  });

  it("an Atlas with nothing behind the page shows the say box, and no Atlas's own", async () => {
    const { user } = await openMainWindow();
    await railTo(user, "Routines");
    expect(
      await screen.findByRole("textbox", { name: "Tell Atlas what to do, and when" }),
    ).toBeVisible();
    expect(screen.queryByRole("region", { name: "Atlas's own" })).toBeNull();
  });

  it("with the routines' read pending no section is drawn, then all draw together", async () => {
    const routines = new FakeRoutines([MARKET, COLD, ...BUILT_INS], [PIPELINE]);
    let answer: () => void = () => undefined;
    const held = new Promise<void>((resolve) => (answer = resolve));
    const read = routines.sources.routines;
    if (!read) throw new Error("no routines source");
    await openRoutines(routines, {
      routines: async () => {
        await held;
        return read();
      },
    });
    expect(sayBox()).toBeInTheDocument();
    for (const label of ["Suggested for you", "Your routines", "Atlas's own"])
      expect(screen.queryByText(label)).toBeNull();
    expect(document.querySelector("main [data-skeleton]")).not.toBeNull();
    await act(async () => answer());
    await screen.findByRole("region", { name: "Your routines" });
    expect(screen.getByRole("region", { name: "Suggested for you" })).toBeInTheDocument();
    expect(screen.getByRole("region", { name: "Atlas's own" })).toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "Coming up" })).toBeNull();
    expect(document.querySelector("main [data-skeleton]")).toBeNull();
  });

  it("a failed read draws its error line with the other sections", async () => {
    const routines = new FakeRoutines([MARKET, ...BUILT_INS], [PIPELINE]);
    routines.failing = true;
    await openRoutines(routines);
    const region = await screen.findByRole("region", { name: "Your routines" });
    expect(region).toHaveTextContent(/couldn't read your routines/i);
    expect(screen.getByRole("region", { name: "Suggested for you" })).toBeInTheDocument();
  });

  it("a Trail record of a routine's run opens Routines", async () => {
    const trail = new FakeTrail(
      [
        {
          id: "r",
          kind: "did",
          text: "Ran Monday market read",
          link: { to: "routines" },
          hoursAgo: 2,
        },
      ],
      NOW,
    );
    const routines = new FakeRoutines([MARKET, ...BUILT_INS]);
    const { user } = await openMainWindow({ sources: { ...routines.sources, ...trail.sources } });
    await searchTo(user, "Activity");
    await unfoldTrail(user);
    await user.click(await screen.findByRole("button", { name: /Ran Monday market read/ }));
    expect(await screen.findByRole("heading", { level: 1, name: "Routines" })).toBeInTheDocument();
  });

  it("lists linked_canvases on a routine card and sheet and opens them in Make", async () => {
    const engine = new FakeEngine();
    const createdAt = Math.floor(NOW.getTime() / 1000) - 600;
    engine.publishedFiles.set("canvas-r-v1", {
      id: "canvas-r-v1",
      task_id: "r-task",
      session_id: "r-chat",
      reply_id: null,
      name: "Weekly review.canvas.tsx",
      kind: "canvas",
      media_type: "text/plain",
      size: 900,
      digest: "digest-r",
      created_at: createdAt,
      version_of: "c-weekly",
    });
    engine.canvases = [
      {
        canvas_id: "c-weekly",
        title: "Weekly review",
        version: 1,
        module: 'export default function C() { return "ok"; }',
        file_id: "canvas-r-v1",
        updated_at: createdAt,
        live_consent: "none",
      },
    ];
    engine.routines.set("weekly-rev", {
      skipped: [],
      id: "weekly-rev",
      name: "Weekly pipeline",
      instruction: "Refresh weekly review",
      trigger: { kind: "schedule", cron: "0 9 * * 1", timezone: "UTC" },
      timezone: "UTC",
      enabled: true,
      next_at: createdAt + 3600,
      runs: [],
      linked_canvases: [
        {
          canvas_id: "c-weekly",
          file_id: "canvas-r-v1",
          title: "Weekly review",
          last_updated_at: createdAt,
        },
      ],
    } as never);

    const { user } = await openMainWindow({ engine });
    await railTo(user, "Routines");
    await screen.findByText("Weekly pipeline");

    const openBtns = await screen.findAllByRole("button", { name: "Open in Make" });
    expect(openBtns.length).toBeGreaterThanOrEqual(1);
    await user.click(openBtns[0] as HTMLElement);
    await screen.findByRole("heading", { level: 1, name: "Weekly review" });
    expect(document.querySelector('[data-piece-open="of:c-weekly"]')).not.toBeNull();

    await railTo(user, "Routines");
    await user.click(await screen.findByRole("button", { name: "Weekly pipeline" }));
    const sheet = await screen.findByRole("dialog", { name: "Weekly pipeline" });
    expect(within(sheet).getByText("Weekly review")).toBeVisible();
    await user.click(within(sheet).getByRole("button", { name: "Open in Make" }));
    await screen.findByRole("heading", { level: 1, name: "Weekly review" });
    expect(document.querySelector('[data-piece-open="of:c-weekly"]')).not.toBeNull();
  });
});
