// A helper's Take over card in a chat stays under the reply whose Task call started that helper,
// whatever turn came later, as Grok Bot draws each hand-over where it was asked: only the hand-over
// still waiting shows Take over, and one handed back keeps its settled line there.
import { screen, waitFor, within } from "@testing-library/react";
import { expect, it } from "vitest";
import type { TaskView } from "../../src/contract/generated";
import { FakeEngine } from "./fake-engine";
import { openMainWindow } from "./open-main-window";
import { engineDoes, messageBox, openFromRail, sessionLog } from "./open-session";

const ASKED = "Working on it: I'll read LinkedIn first.";
const LATER = "Sent Dana the pricing.";
const SIGN_IN = "Atlas needs you to sign in";

const task = (overrides: Partial<TaskView> & Pick<TaskView, "id">): TaskView => ({
  steps: [],
  session_id: "acme",
  instruction: "Build a list of sustainability heads",
  parent_id: null,
  status: "completed",
  wait_reason: null,
  result: "",
  stop_requested: false,
  iterations: 1,
  spent_usd: 0,
  reserved_usd: 0,
  created_at: 1,
  updated_at: 2,
  ...overrides,
});

/** A helper of `parent`, started by its Task call `call`, that asked the user to sign in. */
const helper = (id: string, parent: string, call: string, overrides: Partial<TaskView> = {}) =>
  task({
    id,
    parent_id: parent,
    session_id: `${id}-session`,
    instruction: "Read LinkedIn profiles",
    status: "waiting",
    wait_reason: "sign-in",
    human_control: { task_id: id, purpose: "sign-in", reason: `Sign in to LinkedIn (${id})` },
    started_by: call,
    ...overrides,
  });

/** A chat whose first reply's Task call (`first-call`) started a helper, then a later turn of
 * Atlas's own (a decided card's wake) whose reply is the newest; `second` is that turn's own
 * helper, if any, started by `second-call`. */
async function chatWithALaterTurn(engine: FakeEngine, first: TaskView, second?: TaskView) {
  engine.seed(
    "acme",
    [
      ["rep", "Build a list of 40 sustainability heads"],
      ["atlas", ASKED],
      ["rep", "Send Dana the pricing too"],
      ["atlas", LATER],
    ],
    "Acme",
  );
  const [, asked, , later] = engine.stored.session("acme").messages;
  if (asked) asked.call_ids = ["first-call"];
  if (later) later.call_ids = ["second-call"];
  engine.tasks.set("job", task({ id: "job", status: "waiting", wait_reason: "children" }));
  engine.tasks.set(first.id, first);
  engine.tasks.set("wake", task({ id: "wake", created_at: 3 }));
  if (second) engine.tasks.set(second.id, second);
  const page = await openMainWindow({ engine });
  await openFromRail("Acme");
  return page;
}

const replyHolding = async (words: string) =>
  (await within(sessionLog()).findByText(words)).closest(
    "article[data-role='atlas']",
  ) as HTMLElement;

it("a helper's waiting Take over card stays under the reply that started it after a later turn", async () => {
  const engine = new FakeEngine();
  const { user } = await chatWithALaterTurn(engine, helper("helper", "job", "first-call"));
  const asked = await replyHolding(ASKED);
  const later = await replyHolding(LATER);

  const card = await within(asked).findByRole("region", { name: SIGN_IN });
  expect(card).toHaveTextContent("Sign in to LinkedIn (helper)");
  expect(within(card).getByRole("button", { name: "Take over" })).toBeVisible();
  expect(within(later).queryByRole("region", { name: SIGN_IN })).toBeNull();

  await user.click(within(card).getByRole("button", { name: "Skip" }));
  await waitFor(() =>
    expect(
      within(within(asked).getByRole("region", { name: SIGN_IN })).getByRole("status"),
    ).toHaveTextContent("Skipped"),
  );
  expect(engine.requests.find((r) => r.method === "screen.hand_back")?.params).toMatchObject({
    session_id: "helper-session",
    task_id: "helper",
    ending: "skipped",
  });
  expect(within(later).queryByRole("region", { name: SIGN_IN })).toBeNull();
});

it("a chat shows each hand-over where it was asked: the one handed back settled, only the live one waiting", async () => {
  const engine = new FakeEngine();
  engine.cloud.keepEnding("acme", "first", "done");
  await chatWithALaterTurn(
    engine,
    helper("first", "job", "first-call", { status: "completed", wait_reason: null }),
    helper("second", "wake", "second-call"),
  );
  const asked = await replyHolding(ASKED);
  const later = await replyHolding(LATER);

  const done = await within(asked).findByRole("region", { name: SIGN_IN });
  await waitFor(() => expect(within(done).getByRole("status")).toHaveTextContent("Done"));
  expect(done).toHaveTextContent("Sign in to LinkedIn (first)");
  expect(within(done).queryByRole("button", { name: "Take over" })).toBeNull();
  const waiting = await within(later).findByRole("region", { name: SIGN_IN });
  expect(waiting).toHaveTextContent("Sign in to LinkedIn (second)");
  expect(within(waiting).getByRole("button", { name: "Take over" })).toBeVisible();
  expect(screen.getAllByRole("region", { name: SIGN_IN })).toHaveLength(2);
});

it("a window that followed the reply live keeps its helper's card under it after a later turn", async () => {
  const engine = new FakeEngine();
  engine.seed("acme", [["rep", "Build a list of 40 sustainability heads"]], "Acme");
  engine.tasks.set("job", task({ id: "job", status: "waiting", wait_reason: "children" }));
  const { user } = await openMainWindow({ engine });
  await openFromRail("Acme");
  await user.type(messageBox(), "Open the portal and hand me the screen{Enter}");
  const opening = await engine.nextRun();
  await engineDoes(() => {
    opening.quietStep("task-call");
    opening.send("Opening it now, then I'll hand you the screen.");
    opening.complete();
  });
  engine.tasks.set("helper", helper("helper", "job", "task-call"));
  const asked = await replyHolding("Opening it now, then I'll hand you the screen.");
  await within(asked).findByRole("region", { name: SIGN_IN });

  await user.type(messageBox(), "While you wait, what does a partner portal show?{Enter}");
  const later = await engine.nextRun();
  await engineDoes(() => {
    later.send(LATER);
    later.complete();
  });

  const newest = await replyHolding(LATER);
  expect(within(asked).getByRole("region", { name: SIGN_IN })).toBeVisible();
  expect(within(newest).queryByRole("region", { name: SIGN_IN })).toBeNull();
});

it("a helper that asks again after its Hand back shows Take over, not its first ask's ending", async () => {
  const engine = new FakeEngine();
  engine.cloud.keepEnding("acme", "helper", "done");
  await chatWithALaterTurn(engine, helper("helper", "job", "first-call"));
  const asked = await replyHolding(ASKED);

  const card = await within(asked).findByRole("region", { name: SIGN_IN });
  expect(await within(card).findByRole("button", { name: "Take over" })).toBeVisible();
  expect(within(card).queryByRole("status")).toBeNull();
});
