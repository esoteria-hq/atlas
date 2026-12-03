// Routine creation, accepted scope, direct controls and execution links through the main window.
// Brand v5: routines are cards with a switch, New routine opens from the Say a routine box, and the
// built-in routines are one line.
import { act, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, onTestFinished, vi } from "vitest";
import { setPressUndoMs } from "../../src/renderer/store/voice";
import { phrasesSaid } from "../../src/renderer/store/say";
import type { RoutineSuggestion, RoutineToSave } from "../../src/renderer/api/routines";
import { connector, FakeConnectors } from "./fake-connectors";
import { FakeDocuments } from "./fake-documents";
import { FakeEngine } from "./fake-engine";
import { FakeRoutines } from "./fake-routines";
import { FakeTrail, unfoldTrail } from "./fake-trail";
import { openMainWindow, openOffer, railTo, searchTo, statuses } from "./open-main-window";
import {
  NOW,
  MEETING_PREP,
  at,
  routine,
  MARKET,
  COLD,
  BUILT_INS,
  PIPELINE,
  openRoutines,
  goOffline,
  yours,
  rowOf,
  sayRoutine,
} from "./routines-world";

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(NOW);
});
afterEach(() => vi.useRealTimers());

describe("Routines", () => {
  it("lists the rep's routines with when each runs, last ran and runs next", async () => {
    await openRoutines();
    // No intro sentences: the say box and the rows say it (REDESIGN-R5 09).
    expect(screen.queryByText(/Work you want done on a schedule/)).toBeNull();
    // R49: a 44 px row, how often it runs at its right end; a routine that ran clean says what it
    // does, when it runs next and its last run to a screen reader, not on the page.
    const market = await screen.findByRole("button", { name: "Monday market read" });
    expect(market).toHaveTextContent("Every Monday at 7 am");
    expect(market).not.toHaveTextContent(/Last run|next Mon/);
    expect(market).toHaveAccessibleDescription(
      /Reads the six market sources and writes the market page\..*next Mon 7:00 am.*Last run Mon 7:02 am · Wrote the market page/,
    );
    const cold = rowOf("Deals gone cold");
    // Off: its name in ink-3 and the word its card showed at the right end.
    expect(within(cold).getByText("Every Friday at 4 pm")).toBeInTheDocument();
    expect(within(cold).getByText("off")).toBeInTheDocument();
    expect(within(cold).getByText("Deals gone cold")).toHaveClass("text-ink-3");
    expect(cold).not.toHaveTextContent(/Last run /);
    // The switch and the menu are the row's own keys, outside its button: each takes Tab.
    expect(within(cold).getByRole("button", { name: "Deals gone cold" })).not.toContainElement(
      within(cold).getByRole("switch", { name: "Deals gone cold" }),
    );
    expect(
      within(cold).getByRole("button", { name: "More for Deals gone cold" }),
    ).toBeInTheDocument();
  });

  it("a stuck routine says why and offers its one fix, in place of when it runs next", async () => {
    const stuck = routine({
      id: "own-pipeline",
      name: "Pipeline review",
      cadence: "every Monday at 9 am",
      next: at(12, 9),
      runs: [{ at: at(5, 9), status: "ran", said: "" }],
      stuck: { reason: "HubSpot refused Atlas's sign-in.", fix: "connect", connector: "hubspot" },
    });
    const hubspot = connector({ id: "hubspot", name: "HubSpot", shelf: "crm", status: "need" });
    await openRoutines(
      new FakeRoutines([stuck, MARKET, ...BUILT_INS]),
      new FakeConnectors([hubspot]).sources,
    );
    const card = rowOf("Pipeline review");
    // R49: a stuck routine is no quiet row: its card, raised, with its fix.
    expect(card).toHaveClass("raise");
    // The others are rows with no repeated mark: the title is the button's first thing.
    expect(
      within(rowOf("Monday market read")).getByRole("button", { name: "Monday market read" })
        .firstElementChild?.tagName,
    ).toBe("DIV");
    expect(within(card).getByText("Every Monday at 9 am · stuck")).toBeInTheDocument();
    // The Stuck line says where it stands: never "ran" beside "stuck" (live 2026-11-03 a stuck
    // card's foot read "ran 1:52 pm · completed").
    expect(card).not.toHaveTextContent(/Last run Mon/);
    expect(within(card).getByText("Stuck: HubSpot refused Atlas's sign-in.")).toBeInTheDocument();
    expect(
      await within(card).findByRole("button", { name: "Reconnect HubSpot" }),
    ).toBeInTheDocument();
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

  it("the built-in routines are rows under Atlas's own at the foot, and their switches open from them", async () => {
    const routines = new FakeRoutines([MARKET, ...BUILT_INS]);
    const { user } = await openRoutines(routines);
    await screen.findByRole("button", { name: "Monday market read" });
    const own = screen.getByRole("region", { name: "Atlas's own" });
    expect(
      within(own)
        .getAllByRole("button")
        .map((row) => row.getAttribute("aria-label")),
    ).toEqual(["Morning brief", "Inbox replies", "Quiet-thread follow-up", "Commitment tracker"]);
    // One switched off says so in words, on its row and to a screen reader.
    const off = within(own).getByRole("button", { name: "Quiet-thread follow-up" });
    expect(off).toHaveTextContent(/Off$/);
    expect(off).toHaveAccessibleDescription("Off");
    expect(screen.queryByText(/Atlas also runs its own/)).toBeNull();
    // A built-in with no runs to show opens the built-in routines and their switches.
    await user.click(within(own).getByRole("button", { name: "Commitment tracker" }));
    const sheet = screen.getByRole("dialog", { name: "Built-in routines" });
    const list = within(sheet).getByRole("list", { name: "Built-in routines" });
    expect(within(list).getAllByRole("listitem")).toHaveLength(4);
    expect(
      within(list).getByText("every morning · last run today 7:02 am · 3 waiting for your yes"),
    ).toBeInTheDocument();
    expect(within(list).getByText("every morning · off, reads nothing")).toBeInTheDocument();
    // A routine's sends follow the user's rules too, so the sheet promises the floor, not "never".
    expect(within(sheet).getByText("Before it pays, buys or deletes for good")).toBeInTheDocument();
    expect(within(sheet).queryByText("Send, pay or delete")).toBeNull();

    const follow = within(sheet).getByRole("switch", { name: "Quiet-thread follow-up" });
    expect(follow).toHaveAttribute("aria-checked", "false");
    await user.click(follow);
    await waitFor(() => expect(routines.calls).toEqual(["draft follow"]));
  });

  // Live 2026-10-22 a Run it now beside the 6 am brief read "ran 6 am ×2", and its Open the
  // result went to Approvals, where no brief is.
  it("a brief run twice says both times, and Open the brief opens the brief it wrote", async () => {
    const runs = [
      {
        at: at(9, 12, 56),
        status: "ran" as const,
        said: "Morning brief",
        taskId: "brief-now",
        documentId: "doc-now",
      },
      { at: at(9, 6), status: "ran" as const, said: "Morning brief", taskId: "brief-six" },
    ];
    const routines = new FakeRoutines(
      BUILT_INS.map((r) => (r.id === "brief" ? { ...r, runs } : r)),
    );
    const documents = new FakeDocuments(
      [{ id: "doc-now", kind: "morning", title: "Your Friday brief" }],
      NOW,
    );
    const { user } = await openRoutines(routines, documents.sources);
    // R49: the week is the page's last section, folded behind its key.
    const fold = screen.getByRole("button", { name: "This week" });
    expect(fold).toHaveAttribute("aria-expanded", "false");
    await user.click(fold);
    const week = screen.getByRole("region", { name: "This week" });
    expect(
      within(week).getByRole("button", { name: "Morning brief, 6 am and 12:56 pm" }),
    ).toHaveTextContent("ran 6 am and 12:56 pm");

    await user.click(screen.getByRole("button", { name: "Morning brief" }));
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
    await user.click(screen.getByRole("button", { name: "Morning brief" }));
    const sheet = screen.getByRole("dialog", { name: "Morning brief" });
    expect(within(sheet).getByText("Hasn't run yet")).toBeInTheDocument();
    expect(within(sheet).getByText("Each brief lands on Home, under Today.")).toBeInTheDocument();
  });

  it("with none of the user's own, the say box is the empty state, and templates are one tab in", async () => {
    const { user } = await openRoutines(new FakeRoutines([...BUILT_INS]));
    await screen.findByRole("region", { name: "Atlas's own" });
    // No second empty block (REDESIGN-R5 09): no "No routines yet", no Your routines.
    expect(screen.queryByRole("heading", { name: "No routines yet" })).toBeNull();
    expect(screen.queryByRole("region", { name: "Your routines" })).toBeNull();
    await user.click(sayRoutine());
    const sheet = await screen.findByRole("dialog", { name: "New routine" });
    expect(within(sheet).getByRole("tab", { name: "Describe it" })).toHaveAttribute(
      "aria-selected",
      "true",
    );
    // Its example is the field's placeholder once it opens, not a line on the page.
    expect(
      within(sheet).getByRole("textbox", { name: "What should Atlas do, and when?" }),
    ).toHaveAttribute(
      "placeholder",
      "Like “every Friday at 5, recap my pipeline” or “each morning, chase unpaid invoices”",
    );
    expect(within(sheet).getByRole("tab", { name: /template/i })).toBeInTheDocument();
  });

  it("New routine from a sentence: Atlas reads it, and Create adds it", async () => {
    const routines = new FakeRoutines([MARKET, ...BUILT_INS]);
    const { user } = await openRoutines(routines);
    await screen.findByRole("button", { name: "Monday market read" });
    await user.click(sayRoutine());
    const sheet = await screen.findByRole("dialog", { name: "New routine" });
    expect(within(sheet).getByRole("tab", { name: "Describe it" })).toHaveAttribute(
      "aria-selected",
      "true",
    );
    expect(within(sheet).getByRole("button", { name: "Create routine" })).toBeDisabled();
    // A routine has no Project to pick: Projects are gone.
    expect(within(sheet).queryByRole("group", { name: /Project/ })).not.toBeInTheDocument();
    expect(within(sheet).queryByText(/Project/)).not.toBeInTheDocument();
    await user.type(
      within(sheet).getByRole("textbox", { name: "What should Atlas do, and when?" }),
      "Every Friday at 4, list the deals that went quiet",
    );
    expect(within(sheet).getByRole("status")).toHaveTextContent("Reading it…");
    expect(await within(sheet).findByRole("textbox", { name: "Routine name" })).toHaveValue(
      "Deals gone quiet",
    );
    expect(within(sheet).getByText("Every Friday at 4 pm")).toBeInTheDocument();
    expect(within(sheet).getByText("The deals that went quiet this week.")).toBeVisible();
    expect(within(sheet).queryByText("list the deals that went quiet")).toBeNull();
    expect(within(sheet).getByText("When you stop it")).toBeVisible();
    expect(routines.readings).toEqual(["Every Friday at 4, list the deals that went quiet"]);

    await user.click(within(sheet).getByRole("button", { name: "Create routine" }));
    await waitFor(() => expect(statuses()).toContain("Added Deals gone quiet.Undo"));
    expect(routines.calls).toEqual(["save new Deals gone quiet: every Friday at 4 pm"]);
    expect(rowOf("Deals gone quiet")).toBeInTheDocument();
  });

  it("reads a template against current sources and saves it under the template's name", async () => {
    const routines = new FakeRoutines([MARKET, ...BUILT_INS]);
    routines.read = () => ({
      name: "Weekday meeting briefs", // Atlas's name; its suggestion goes by the template's
      description: "Today’s meetings",
      task: "Brief me on today’s meetings",
      trigger: { kind: "schedule", cron: "0 8 * * 1-5" },
      scheduleSaid: "Every weekday at 8 am",
      timezone: "UTC",
    });
    const { user } = await openRoutines(routines);
    // R49: one way to templates, the composer's Templates tab. The say box holds the app map's
    // anchor, so a link to it opens the composer there (answer-place-links.test.tsx).
    expect(screen.queryByRole("button", { name: "Start from a template" })).toBeNull();
    expect(sayRoutine().closest("[data-ui-anchor]")).toHaveAttribute("data-ui-anchor", "templates");
    await user.click(sayRoutine());
    const sheet = await screen.findByRole("dialog", { name: "New routine" });
    const templates = within(sheet).getByRole("tab", { name: "Templates" });
    await user.click(templates);
    await user.click(within(sheet).getByRole("button", { name: /^Meeting prep/ }));
    const name = await within(sheet).findByRole("textbox", { name: "Routine name" });
    expect(name).toHaveValue("Meeting prep");
    await user.type(name, " for clients"); // still the user's to change
    expect(within(sheet).getByText("Every weekday at 8 am")).toBeInTheDocument();
    await user.click(within(sheet).getByRole("button", { name: "Create routine" }));
    await waitFor(() =>
      expect(routines.calls).toEqual(["save new Meeting prep for clients: every weekday at 8 am"]),
    );
    expect(routines.readings).toEqual([MEETING_PREP]);
  });

  it("a template Atlas suggests says what Atlas saw, and the rest keep their own words", async () => {
    const replies: RoutineSuggestion = {
      id: "replies-i-owe",
      name: "Replies I owe",
      what: "lists who is waiting on your reply and what you promised, with a draft for each",
      cadence: "every weekday at 8 am",
      evidence: "Dana Whitfield and Omar Reyes are waiting on your reply.",
      subjects: [{ name: "Dana Whitfield", page: "people/dana-whitfield.md" }],
      figure: { book: "grow", amount_cents: 4_800_000, currency: "USD" },
    };
    const { user } = await openRoutines(new FakeRoutines([MARKET, ...BUILT_INS], [replies]));
    await user.click(sayRoutine());
    const sheet = await screen.findByRole("dialog", { name: "New routine" });
    await user.click(within(sheet).getByRole("tab", { name: "Templates" }));
    const list = within(sheet).getByRole("list", { name: "Templates" });
    const owed = within(list).getByRole("button", { name: /^Replies I owe/ });
    expect(owed).toHaveTextContent("Dana Whitfield and Omar Reyes are waiting on your reply.");
    expect(owed).not.toHaveTextContent("Weekdays at 5 pm");
    expect(within(list).getByRole("button", { name: /^Meeting prep/ })).toHaveTextContent(
      "Weekdays at 8 am, a brief on each meeting with people outside your company: who they are, where things stand, what to ask.",
    );
  });

  it("each ⋯ runs it now, edits it, or deletes it after asking, with Undo", async () => {
    const routines = new FakeRoutines([MARKET, COLD, ...BUILT_INS]);
    const { user } = await openRoutines(routines);
    await user.click(await screen.findByRole("button", { name: "More for Monday market read" }));
    expect(screen.getAllByRole("menuitem").map((item) => item.textContent)).toEqual([
      "Edit",
      "Run now",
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
    // Atlas reads the change against the routine it keeps, by its id.
    expect(routines.readings).toEqual([
      "own-market: Every Monday at 7 am, reads the six market sources and writes the market page.",
    ]);
    await user.click(within(sheet).getByRole("button", { name: "Save changes" }));
    await waitFor(() => expect(statuses()).toContain("Saved Monday market read."));
    expect(routines.calls).toEqual(["save own-market Monday market read: every Friday at 4 pm"]);
  });

  it("Edit includes the saved end date in the words Atlas reads", async () => {
    const routines = new FakeRoutines([
      { ...MARKET, endsAt: new Date(2026, 9, 31, 17, 30).getTime() / 1000 },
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
    const routines = new FakeRoutines([{ ...MARKET, endsAt: Date.UTC(2026, 9, 31) / 1000 }]);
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

  it("a card opens its panel: what it does, how often, next and its end, its runs as rows, and its keys", async () => {
    const routines = new FakeRoutines([MARKET, COLD, ...BUILT_INS]);
    const { user } = await openRoutines(routines);
    await screen.findByRole("button", { name: "Monday market read" });
    await user.click(within(yours()).getByRole("button", { name: /^Monday market read/ }));
    const sheet = screen.getByRole("dialog", { name: "Monday market read" });
    expect(
      within(sheet).getByText("Reads the six market sources and writes the market page."),
    ).toBeInTheDocument();
    expect(within(sheet).getByText("Every Monday at 7 am")).toBeInTheDocument();
    expect(within(sheet).getByText("Mon 7:00 am")).toBeInTheDocument();
    expect(within(sheet).getByText("When you stop it")).toBeInTheDocument();
    expect(within(sheet).queryByText("Send, pay or delete")).toBeNull();
    const runs = within(sheet).getByRole("list", { name: "Recent runs" });
    expect(within(runs).getByText("Wrote the market page")).toBeInTheDocument();
    expect(within(runs).getByText("Monday, 7:02 am")).toBeInTheDocument();
    // A run that left nothing waiting for the user has no key: no Open the result, no Review.
    expect(within(runs).queryByRole("button")).toBeNull();
    for (const key of ["Run it now", "Edit", "Pause", "Delete"])
      expect(within(sheet).getByRole("button", { name: key })).toBeEnabled();
    await user.click(within(sheet).getByRole("button", { name: "Pause" }));
    await waitFor(() => expect(routines.calls).toEqual(["off own-market"]));
  });

  it("an off routine's runs offer Set it to Draft instead of Run it now", async () => {
    const routines = new FakeRoutines([MARKET, COLD, ...BUILT_INS]);
    const { user } = await openRoutines(routines);
    await screen.findByRole("button", { name: "Monday market read" });
    await user.click(within(yours()).getByRole("button", { name: /^Deals gone cold/ }));
    const sheet = screen.getByRole("dialog", { name: "Deals gone cold" });
    expect(within(sheet).getByText("Hasn't run yet")).toBeInTheDocument();
    expect(within(sheet).queryByRole("button", { name: "Run it now" })).toBeNull();
    expect(within(sheet).queryByRole("button", { name: "Pause" })).toBeNull();
    await user.click(within(sheet).getByRole("button", { name: "Resume" }));
    await waitFor(() => expect(routines.calls).toEqual(["draft own-cold"]));
  });

  it("says when a run is already going, and when Atlas couldn't start it", async () => {
    const routines = new FakeRoutines([MARKET, ...BUILT_INS]);
    routines.runAnswer = "running";
    const { user } = await openRoutines(routines, {});
    await user.click(await screen.findByRole("button", { name: "More for Monday market read" }));
    await user.click(screen.getByRole("menuitem", { name: "Run now" }));
    await waitFor(() => expect(statuses()).toContain("Monday market read is already running."));
  });

  it("Atlas's suggestions sit above the list as rows, each opening to Add and Dismiss", async () => {
    const quarterly: RoutineSuggestion = {
      id: "s-quarter",
      name: "Quarter-end chase",
      what: "list the deals due to close this quarter",
      cadence: "every Monday at 9 am",
      evidence: "You asked about the quarter's deals four times this month.",
    };
    const routines = new FakeRoutines([MARKET, ...BUILT_INS], [PIPELINE, quarterly]);
    const { user } = await openRoutines(routines);
    const offer = await openOffer(user, "Friday pipeline recap");
    expect(
      within(offer).getByText("You wrote a pipeline recap the last three Fridays."),
    ).toBeInTheDocument();
    expect(within(offer).getByText("Recap the week's pipeline changes")).toBeInTheDocument();
    expect(within(offer).getByText("Every Friday at 5 pm")).toBeInTheDocument();
    expect(screen.queryByText("From how you've worked lately. Only you see these.")).toBeNull();

    await user.click(within(offer).getByRole("button", { name: "Add routine" }));
    await waitFor(() => expect(statuses()).toContain("Added Friday pipeline recap.Undo"));
    expect(rowOf("Friday pipeline recap")).toBeInTheDocument();

    const other = await openOffer(user, "Quarter-end chase");
    await user.click(within(other).getByRole("button", { name: "Dismiss" }));
    await waitFor(() =>
      expect(statuses()).toContain(
        "Dismissed Quarter-end chase. Atlas won't suggest it again for 30 days.Undo",
      ),
    );
    expect(screen.queryByRole("region", { name: "Quarter-end chase" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Quarter-end chase" })).toBeNull();
    await user.click(
      screen.getByRole("button", {
        name: "Undo: Dismissed Quarter-end chase. Atlas won't suggest it again for 30 days",
      }),
    );
    expect(await screen.findByRole("button", { name: "Quarter-end chase" })).toBeInTheDocument();
    expect(routines.calls).toEqual([
      "add s-pipeline",
      "dismiss s-quarter",
      "restore suggestion s-quarter",
    ]);
  });

  it("an open suggestion closes back to its row from its own Close card key", async () => {
    const routines = new FakeRoutines([MARKET, ...BUILT_INS], [PIPELINE]);
    const { user } = await openRoutines(routines);
    const offer = await openOffer(user, "Friday pipeline recap");

    await user.click(within(offer).getByRole("button", { name: "Close card" }));
    const row = await screen.findByRole("button", { name: "Friday pipeline recap" });
    expect(screen.queryByRole("button", { name: "Add routine" })).toBeNull();
    await waitFor(() => expect(row).toHaveFocus());
    expect(routines.calls).toEqual([]);
  });

  it("a suggestion's yes still adds it when the user leaves the page during its Undo", async () => {
    const engine = new FakeEngine();
    const routines = new FakeRoutines([MARKET, ...BUILT_INS], [PIPELINE]);
    const { user } = await openRoutines(routines, {}, engine);
    // The window's harness gives a pressed yes no Undo; this one waits one out, as for the user.
    setPressUndoMs(1_500);
    onTestFinished(() => setPressUndoMs(0));
    const offer = await openOffer(user, "Friday pipeline recap");

    await user.click(within(offer).getByRole("button", { name: "Add routine" }));
    await railTo(user, "Home");
    expect(routines.calls).toEqual([]);

    await waitFor(() => expect(routines.calls).toEqual(["add s-pipeline"]));
    expect(engine.requests.filter((r) => r.method === "approval.decide")).toEqual([]);
  });

  it("“Add it” said to an open suggestion adds it on the card, never in a new chat", async () => {
    // A live profile, 2026-11-17 10:03 EST: "Add it" said to the lit "Deals gone cold" read as
    // nothing (the card had no yes word) and went into a new chat, which wrote its own routine.
    const engine = new FakeEngine();
    const routines = new FakeRoutines([MARKET, ...BUILT_INS], [PIPELINE]);
    const { user, say } = await openRoutines(routines, {}, engine);
    const offer = await openOffer(user, "Friday pipeline recap");
    expect(within(offer).getByText("“Add it”")).toBeInTheDocument();

    expect(await say("Add it.")).toMatchObject({ kind: "acted" });
    expect(engine.reader.sent.at(-1)).toMatchObject({ words: "Add it.", yes_word: "Add" });
    // The card says what it heard, with its Undo, then adds the suggestion itself.
    expect(within(offer).getByText(/Adding the routine/)).toBeInTheDocument();
    await waitFor(() => expect(routines.calls).toEqual(["add s-pipeline"]), { timeout: 8_000 });
  }, 15_000);

  it("a card's own words the engine can't read need a click on it, never go to a chat", async () => {
    const engine = new FakeEngine();
    const routines = new FakeRoutines([MARKET, ...BUILT_INS], [PIPELINE]);
    const { user, say } = await openRoutines(routines, {}, engine);
    await openOffer(user, "Friday pipeline recap");
    engine.reader.reads("Add it", { verb: "none" });

    expect(await say("Add it")).toMatchObject({
      kind: "refused",
      card: "routine-suggestion-s-pipeline",
    });
    expect(routines.calls).toEqual([]);
  });

  it("the example phrases name the user's own routines and stay said, never printed", async () => {
    const routines = new FakeRoutines([MARKET, COLD, ...BUILT_INS]);
    const { say } = await openRoutines(routines);
    await screen.findByRole("button", { name: "Monday market read" });
    // R49: the say box is the one invitation; the phrases stay said, never printed.
    expect(screen.queryByText("and say")).toBeNull();
    expect(phrasesSaid("Turn on Deals gone cold")).toHaveLength(1);
    expect(phrasesSaid("Run Monday market read now")).toHaveLength(1);
    expect(phrasesSaid("What did my routines find this week?")).toHaveLength(0);

    expect((await say("Run Monday market read now")).kind).toBe("acted");
    await waitFor(() => expect(routines.calls).toEqual(["run own-market"]));
  });

  it("with none of the user's own, the say box is the one invitation; Atlas's suggestion is a row to open", async () => {
    const routines = new FakeRoutines(
      [...BUILT_INS],
      [
        {
          id: "s-recap",
          name: "Friday pipeline recap",
          what: "recap the week's pipeline changes",
          cadence: "every Friday at 5 pm",
          evidence: "You wrote a pipeline recap by hand the last three Fridays.",
        },
      ],
    );
    const { user } = await openRoutines(routines);
    const row = await screen.findByRole("button", { name: "Friday pipeline recap" });
    expect(row).toHaveTextContent("Every Friday at 5 pm");
    // Nothing lit, no second printed invitation beside the say box (REDESIGN-R5 P10).
    expect(document.querySelectorAll(".dotlight")).toHaveLength(0);
    expect(screen.queryAllByText("and say")).toHaveLength(0);
    // Opened, the suggestion is the lit card, and it prints its words.
    const offer = await openOffer(user, "Friday pipeline recap");
    expect(offer.closest("[data-card]")).toHaveClass("dotlight");
    expect(
      screen.getByText("You wrote a pipeline recap by hand the last three Fridays."),
    ).toBeVisible();
    // R122 (W10): while it is lit, its words are the page's one invitation: the say box's own
    // "and say it" is not drawn.
    const box = screen.getByRole("button", { name: /Say a routine and Atlas sets it up/ });
    await waitFor(() =>
      expect(within(box).getByText("and say it").closest(".invisible")).not.toBeNull(),
    );
  });

  it("with none of the rep's own and nothing Atlas suggests, offers no example", async () => {
    await openRoutines(new FakeRoutines([...BUILT_INS]));
    await screen.findByRole("region", { name: "Atlas's own" });
    expect(screen.queryByText("and say")).toBeNull();
  });

  it("says when Atlas can't read the routines, which keep running as they were set", async () => {
    const routines = new FakeRoutines([MARKET, ...BUILT_INS]);
    routines.failing = true;
    const { user } = await openRoutines(routines);
    // One line, what did not happen and what is safe (R29).
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Atlas couldn't read your routines. Nothing was changed.",
    );
    routines.failing = false;
    await user.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByRole("button", { name: "Monday market read" })).toBeInTheDocument();
  });

  it("a routine that is running says so on its card", async () => {
    await openRoutines(new FakeRoutines([{ ...MARKET, running: true }, ...BUILT_INS]));
    await screen.findByRole("button", { name: "Monday market read" });
    expect(within(rowOf("Monday market read")).getByText("Running now")).toBeInTheDocument();
  });

  it("Keep it goes back to the routine's runs", async () => {
    const routines = new FakeRoutines([MARKET, ...BUILT_INS]);
    const { user } = await openRoutines(routines);
    await screen.findByRole("button", { name: "Monday market read" });
    await user.click(within(yours()).getByRole("button", { name: /^Monday market read/ }));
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

    await user.click(within(yours()).getByRole("button", { name: /^Monday market read/ }));
    const sheet = screen.getByRole("dialog", { name: "Monday market read" });
    for (const key of ["Edit", "Run it now", "Pause", "Delete"])
      expect(within(sheet).getByRole("button", { name: key })).toBeDisabled();
    await user.click(within(sheet).getByRole("button", { name: "Close" }));

    await user.click(sayRoutine());
    const drawer = await screen.findByRole("dialog", { name: "New routine" });
    await user.click(within(drawer).getByRole("tab", { name: "Templates" }));
    await user.click(within(drawer).getByRole("button", { name: /^Meeting prep/ }));
    expect(within(drawer).getByRole("button", { name: "Create routine" })).toBeDisabled();
  });

  it("an Atlas with nothing behind the page shows the say box alone, and no Atlas's own", async () => {
    const { user } = await openMainWindow();
    await railTo(user, "Routines");
    expect(await screen.findByRole("button", { name: /^Say a routine/ })).toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "Your routines" })).toBeNull();
    expect(screen.queryByRole("region", { name: "Atlas's own" })).toBeNull();
    expect(screen.queryByRole("dialog", { name: "Built-in routines" })).toBeNull();
  });

  it("R94: with the routines' read pending no section is drawn, then all three draw together", async () => {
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
    expect(sayRoutine()).toBeInTheDocument();
    // The read is pending: no section label is in the DOM, only the say box and the skeleton.
    for (const label of ["Suggested by Atlas", "Your routines", "Atlas's own"])
      expect(screen.queryByText(label)).toBeNull();
    expect(document.querySelector("main [data-skeleton]")).not.toBeNull();
    await act(async () => answer());
    // The three come in one paint: by the time one is there, all are.
    await screen.findByRole("region", { name: "Your routines" });
    expect(screen.getByRole("region", { name: "Suggested by Atlas" })).toBeInTheDocument();
    expect(screen.getByRole("region", { name: "Atlas's own" })).toBeInTheDocument();
    expect(document.querySelector("main [data-skeleton]")).toBeNull();
  });

  it("R94: a failed read draws its error line with the other sections", async () => {
    const routines = new FakeRoutines([MARKET, ...BUILT_INS], [PIPELINE]);
    routines.failing = true;
    await openRoutines(routines);
    const region = await screen.findByRole("region", { name: "Your routines" });
    expect(region).toHaveTextContent(/couldn't read your routines/i);
    expect(screen.getByRole("region", { name: "Suggested by Atlas" })).toBeInTheDocument();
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
    await searchTo(user, "What Atlas did");
    await unfoldTrail(user);
    await user.click(await screen.findByRole("button", { name: /Ran Monday market read/ }));
    expect(await screen.findByRole("heading", { level: 1, name: "Routines" })).toBeInTheDocument();
  });
});
