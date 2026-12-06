// Focus after a wait takes one rule (A-HELD-3 (4), `focusFree` in `app/shell/keep-place.ts`):
// a place that puts focus somewhere once a read lands, a frame passes or a timer runs takes it only
// from nothing, the body, `main`, or what held focus as the wait began. An arrival's wait began at
// the page change (keep-place's note); a wait the user's own press began notes at that press.
// Each test moves focus during the wait, and each failed before its place took the rule.
import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { QueryClient } from "@tanstack/react-query";
import type userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { AskedQuestion } from "../../src/contract/generated";
import { AREAS } from "../../src/renderer/app/work/areas";
import { atlasWork } from "./fake-atlas-work";
import { FakeEngine } from "./fake-engine";
import { engineSkill } from "./fake-skills";
import { calendar, NOW, panel, RECORD, rolodex, sources, toAcme } from "./meeting-world";
import { openMainWindow, railTo, shownCard } from "./open-main-window";
import { sessionLog } from "./open-session";

/** One animation frame, after the ones already asked for. */
const frame = () => act(() => new Promise<void>((done) => requestAnimationFrame(() => done())));
const frames = async (n: number) => {
  for (let i = 0; i < n; i++) await frame();
};

/** The Acme chat in the rail, and every start's skill. */
function withAcme() {
  const engine = new FakeEngine();
  engine.skills.entries = AREAS.flatMap((area) => area.starters.map((s) => engineSkill(s.skill)));
  // The fake engine's own identifier for the user. allow-word: rep
  engine.rep.mailbox = { provider: "google", address: "jordan@acme.com" } as never; // allow-word: rep
  engine.seed(
    "acme",
    [
      ["rep", "How is Acme doing?"],
      ["atlas", "Acme renews in March."],
    ],
    "Acme",
  );
  return engine;
}

const railRow = (name: string) =>
  within(screen.getByRole("navigation", { name: "Atlas" })).getByRole("button", { name });

const submits = (engine: FakeEngine) => engine.calls.filter((call) => call === "prompt.submit");

/** Return on the Acme row opens that chat, its box empty, and sends nothing more. */
async function returnOpensAcme(
  engine: FakeEngine,
  user: ReturnType<typeof userEvent.setup>,
  sent: number,
) {
  await user.keyboard("{Enter}");
  expect(await within(sessionLog()).findByText("Acme renews in March.")).toBeVisible();
  expect(submits(engine)).toHaveLength(sent);
  expect(screen.getByRole("textbox", { name: "Message Atlas" })).toHaveValue("");
}

// Group (a): the places that land in a box where Return sends.

it("a new chat learning its id takes no focus: a rail chat row the user moved to keeps it", async () => {
  const engine = withAcme();
  const { user } = await openMainWindow({ engine });
  await user.click(screen.getByRole("button", { name: "Start a new chat" }));
  const box = await screen.findByRole("textbox", { name: "Message Atlas" });
  await user.type(box, "And Globex?");
  // The new chat's id is held: the engine has not answered yet.
  const made: (() => void)[] = [];
  const create = engine.handlers["session.create"];
  engine.handlers["session.create"] = (params, exchange) =>
    void made.push(() => create(params, exchange));
  await user.keyboard("{Enter}");
  await waitFor(() => expect(made).not.toHaveLength(0));
  const row = railRow("Acme");
  act(() => row.focus());
  act(() => {
    for (const answer of made.splice(0)) answer();
  });
  await engine.nextRun();
  await frames(2);
  expect(document.activeElement).toBe(row);
  await returnOpensAcme(engine, user, 1);
});

it("an unfinished start's box, looked for each frame, leaves focus on a rail chat row moved to meanwhile, from the command menu", async () => {
  const engine = withAcme();
  const { user } = await openMainWindow({ engine });
  // Chosen in the command menu (⌘K), the start opens a new chat with its words in the box; the
  // box is looked for each frame (start.ts). Before the next frame the user moves to the rail's
  // chat row.
  await user.keyboard("{Meta>}k{/Meta}");
  const search = screen.getByRole("dialog", { name: "Search" });
  await user.type(within(search).getByRole("combobox", { name: "Search" }), "People to sell to");
  // The first match is the start itself (`starter:prospecting`); its words are "Find me ".
  const [option] = await within(search).findAllByRole("option", { name: /People to sell to/ });
  if (!option) throw new Error("no People to sell to in the menu");
  expect(option).toHaveAttribute("id", "palette-option-starter:prospecting");
  fireEvent.click(option);
  const row = railRow("Acme");
  act(() => row.focus());
  await frames(3);
  expect(screen.getByRole("textbox", { name: "Message Atlas" })).toHaveValue("Find me ");
  expect(document.activeElement).toBe(row);
  await returnOpensAcme(engine, user, 0);
});

it("a chat chosen from the folded rail's menu leaves focus on a rail key moved to before its box draws", async () => {
  const engine = withAcme();
  const { user } = await openMainWindow({ engine });
  await user.click(screen.getByRole("button", { name: "Collapse sidebar" }));
  const chats = screen.getByRole("button", { name: /^Chats/ });
  act(() => chats.focus());
  await user.keyboard("{ArrowRight}");
  const menu = await screen.findByRole("menu", { name: "Chats" });
  await user.keyboard("{ArrowDown}{ArrowDown}");
  expect(within(menu).getByRole("menuitem", { name: "Acme" })).toHaveFocus();
  fireEvent.keyDown(within(menu).getByRole("menuitem", { name: "Acme" }), { key: "Enter" });
  // Before the composer's frame, the user moves on to the rail's Calendar key.
  const calendar = railRow("Calendar");
  act(() => calendar.focus());
  await frames(3);
  expect(await within(sessionLog()).findByText("Acme renews in March.")).toBeVisible();
  expect(document.activeElement).toBe(calendar);
});

/** Opens the main window with a hold on its query cache, so a test can make a read land again. */
async function openWithReads(options: Parameters<typeof openMainWindow>[0]) {
  const clients = vi.spyOn(QueryClient.prototype, "mount");
  const opened = await openMainWindow(options);
  const queries = clients.mock.contexts.at(-1) as QueryClient;
  clients.mockRestore();
  return { ...opened, queries };
}

const LISTS: AskedQuestion = {
  question: "Which list should I add these 40 leads to?",
  options: ["Q4 Outbound", "Enterprise renewals", "A new list"],
  answer_kind: "choice",
  presentation: "question",
};

it("a question's own words box takes focus once per Something else, never again when the card is drawn anew", async () => {
  const engine = new FakeEngine();
  atlasWork(
    engine,
    "leads",
    { title: "Weekly leads", needs_you: true },
    { status: "waiting", wait_reason: "answer" },
  );
  let asideUntil: number | null = null;
  engine.handlers["task.questions"] = (_params, { answer }) =>
    answer({ question_id: "q-1", questions: [LISTS], set_aside_until: asideUntil });
  const { user, queries } = await openWithReads({ engine });
  await railTo(user, /^Needs you/);
  const card = within(await shownCard(LISTS.question));
  await user.click(card.getByRole("button", { name: "Something else…" }));
  expect(card.getByRole("textbox", { name: "Your answer" })).toHaveFocus();
  const row = railRow("Calendar");
  act(() => row.focus());
  // Set aside from elsewhere and brought back: the card's read lands twice and its box is drawn
  // anew, focus still on the rail.
  asideUntil = Date.now() / 1000 + 3600;
  await act(() => queries.invalidateQueries());
  await waitFor(() => expect(card.queryByRole("textbox", { name: "Your answer" })).toBeNull());
  asideUntil = null;
  await act(() => queries.invalidateQueries());
  await card.findByRole("textbox", { name: "Your answer" });
  await frame();
  expect(document.activeElement).toBe(row);
});

describe("a meeting's write-up", () => {
  afterEach(() => vi.useRealTimers());

  it("Tell Atlas's box takes focus once per press, never again when its promise is drawn anew", async () => {
    vi.useFakeTimers({ toFake: ["Date"] });
    vi.setSystemTime(NOW);
    const meetings = calendar();
    const { user, queries } = await openWithReads({
      engine: rolodex(),
      sources: sources(meetings),
    });
    await toAcme(user);
    const writeUp = within(panel("Write-up"));
    await user.click(writeUp.getByRole("button", { name: "Tell Atlas: Which deck?" }));
    expect(writeUp.getByRole("textbox", { name: "Which deck?" })).toHaveFocus();
    const row = railRow("Calendar");
    act(() => row.focus());
    // The write-up is read again with the promise's words changed: its card is drawn anew.
    const yours = RECORD.yours.map((c) =>
      c.index === 1 ? { ...c, task: "Share the pilot results deck again" } : c,
    );
    meetings.pages.set("acme", { record: { ...RECORD, yours } });
    await act(() => queries.invalidateQueries());
    await writeUp.findByRole("region", { name: "Share the pilot results deck again" });
    await frame();
    expect(writeUp.getByRole("textbox", { name: "Which deck?" })).toBeInTheDocument();
    expect(document.activeElement).toBe(row);
  });
});
