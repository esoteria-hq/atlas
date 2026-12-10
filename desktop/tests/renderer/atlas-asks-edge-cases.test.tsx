// Multi-question step validation, optional/subagent question lifecycles, dismiss errors, and retry.
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it } from "vitest";
import { RPC_ERROR_CODES, type TaskView } from "../../src/contract/generated";
import { AnsweredQuestionCard } from "../../src/renderer/app/cards/QuestionCard";
import { FakeEngine } from "./fake-engine";
import { openMainWindow } from "./open-main-window";
import { engineDoes, messageBox, openFromRail, sessionLog } from "./open-session";

const keysOf = (card: HTMLElement) => {
  const options = within(card).queryByRole("group");
  return within(card)
    .getAllByRole("button")
    .filter((key) => !options?.contains(key))
    .map((key) => key.textContent);
};

function waiting(engine: FakeEngine, id: string, session: string, parent: string | null): void {
  const task: TaskView = {
    steps: [],
    id,
    session_id: session,
    instruction: parent ? "Compare renewal dates" : "Draft the renewal",
    parent_id: parent,
    status: "waiting",
    wait_reason: "answer",
    result: "",
    stop_requested: false,
    iterations: 1,
    spent_usd: 0,
    reserved_usd: 0,
    created_at: 1,
    updated_at: 2,
  };
  engine.tasks.set(id, task);
}

async function openAcme(engine: FakeEngine) {
  engine.seed(
    "acme",
    [
      ["rep", "Draft the renewal"],
      ["atlas", "Which version should it follow?"],
    ],
    "Acme",
  );
  const page = await openMainWindow({ engine });
  await openFromRail("Acme");
  await within(sessionLog()).findByText("Which version should it follow?");
  return page;
}

it("several questions: clicking Done with trailing questions unanswered stays on the unanswered step and never submits undefined", async () => {
  const engine = new FakeEngine();
  waiting(engine, "t1", "acme", null);
  engine.handlers["task.questions"] = (_params, { answer }) =>
    answer({
      question_id: "q1",
      questions: [
        {
          question: "Which region?",
          options: ["India", "Europe"],
          answer_kind: "choice",
          presentation: "question",
        },
        {
          question: "Which segment?",
          options: ["Enterprise", "Startup"],
          answer_kind: "choice",
          presentation: "question",
        },
      ],
    });
  const { user } = await openAcme(engine);
  const asks = await screen.findByRole("region", { name: "Which region?" });
  await user.click(within(asks).getByRole("button", { name: "India" }));
  expect(within(asks).getByText("Which segment?")).toBeInTheDocument();

  await user.click(within(asks).getByRole("button", { name: "Done" }));

  expect(engine.calls).not.toContain("task.answer");
  expect(within(asks).getByText("Which segment?")).toBeInTheDocument();
});

it("several questions: going Back and unpicking all multi-select picks clears the prior answer", async () => {
  const engine = new FakeEngine();
  waiting(engine, "t1", "acme", null);
  engine.handlers["task.questions"] = (_params, { answer }) =>
    answer({
      question_id: "q1",
      questions: [
        {
          question: "Which accounts?",
          options: ["Northwind", "Halcyon"],
          answer_kind: "choice",
          multi_select: true,
          presentation: "question",
        },
        {
          question: "Which segment?",
          options: ["Enterprise", "Startup"],
          answer_kind: "choice",
          presentation: "question",
        },
      ],
    });
  const { user } = await openAcme(engine);
  const asks = await screen.findByRole("region", { name: "Which accounts?" });
  await user.click(within(asks).getByRole("button", { name: "Northwind" }));
  await user.click(within(asks).getByRole("button", { name: "Next" }));
  await user.click(within(asks).getByRole("button", { name: "Startup" }));
  await user.click(within(asks).getByRole("button", { name: "Back" }));
  await user.click(within(asks).getByRole("button", { name: "Northwind" }));
  expect(within(asks).getByRole("button", { name: "Northwind" })).toHaveAttribute(
    "aria-pressed",
    "false",
  );
  await user.click(within(asks).getByRole("button", { name: "Next" }));

  await user.click(within(asks).getByRole("button", { name: "Done" }));

  expect(engine.calls).not.toContain("task.answer");
  expect(within(asks).getByText("Which accounts?")).toBeInTheDocument();
});

it("several questions: going Back and clearing custom text clears the prior answer", async () => {
  const engine = new FakeEngine();
  waiting(engine, "t1", "acme", null);
  engine.handlers["task.questions"] = (_params, { answer }) =>
    answer({
      question_id: "q1",
      questions: [
        {
          question: "Anything to add?",
          options: [],
          answer_kind: "text",
          presentation: "question",
        },
        {
          question: "Which segment?",
          options: ["Enterprise", "Startup"],
          answer_kind: "choice",
          presentation: "question",
        },
      ],
    });
  const { user } = await openAcme(engine);
  const asks = await screen.findByRole("region", { name: "Anything to add?" });
  await user.type(within(asks).getByRole("textbox", { name: "Your answer" }), "Keep discounts");
  await user.click(within(asks).getByRole("button", { name: "Next" }));
  await user.click(within(asks).getByRole("button", { name: "Startup" }));
  await user.click(within(asks).getByRole("button", { name: "Back" }));
  await user.clear(within(asks).getByRole("textbox", { name: "Your answer" }));
  await user.click(within(asks).getByRole("button", { name: "Next" }));

  await user.click(within(asks).getByRole("button", { name: "Done" }));

  expect(engine.calls).not.toContain("task.answer");
  expect(within(asks).getByText("Anything to add?")).toBeInTheDocument();
});

it("several questions: skipping a multi-select question clears its picks so Back and Next preserve skipped", async () => {
  const engine = new FakeEngine();
  waiting(engine, "t1", "acme", null);
  engine.handlers["task.questions"] = (_params, { answer }) =>
    answer({
      question_id: "q1",
      questions: [
        {
          question: "Which accounts?",
          options: ["Northwind", "Halcyon"],
          answer_kind: "choice",
          multi_select: true,
          presentation: "question",
        },
        {
          question: "Which segment?",
          options: ["Enterprise", "Startup"],
          answer_kind: "choice",
          presentation: "question",
        },
      ],
    });
  const { user } = await openAcme(engine);
  const asks = await screen.findByRole("region", { name: "Which accounts?" });
  await user.click(within(asks).getByRole("button", { name: "Northwind" }));
  await user.click(within(asks).getByRole("button", { name: "Skip" }));
  await user.click(within(asks).getByRole("button", { name: "Back" }));

  expect(within(asks).getByRole("button", { name: "Northwind" })).toHaveAttribute(
    "aria-pressed",
    "false",
  );
  await user.click(within(asks).getByRole("button", { name: "Next" }));
  await user.click(within(asks).getByRole("button", { name: "Startup" }));
  await user.click(within(asks).getByRole("button", { name: "Done" }));

  const run = await engine.nextRun();
  expect(run.prompt).toBe("Which accounts?: skipped\nWhich segment?: Startup");
});

it("an optional chat question offers no dead Skip or Dismiss button", async () => {
  const engine = new FakeEngine();
  waiting(engine, "t1", "acme", null);
  const task = engine.tasks.get("t1");
  if (!task) throw new Error("The test task was not seeded");
  engine.tasks.set("t1", {
    ...task,
    status: "running",
    wait_reason: null,
    optional_question_id: "market",
  });
  engine.handlers["task.questions"] = (_params, { answer }) =>
    answer({
      question_id: "market",
      blocking: false,
      questions: [
        {
          question: "Which market?",
          options: ["US", "UK"],
          answer_kind: "choice",
          presentation: "question",
        },
      ],
    });
  await openAcme(engine);
  const asks = await screen.findByRole("region", { name: "Which market?" });
  expect(keysOf(asks)).toEqual([]);
});

it("a refused chat question dismiss surfaces a problem alert instead of silently swallowing it", async () => {
  const engine = new FakeEngine();
  waiting(engine, "t1", "acme", null);
  engine.handlers["task.questions"] = (_params, { answer }) =>
    answer({
      question_id: "q1",
      questions: [
        {
          question: "Which version?",
          options: ["Current", "Previous"],
          answer_kind: "choice",
          presentation: "question",
        },
      ],
    });
  engine.handlers["task.dismiss_question"] = (_params, { answer }) => answer({ accepted: false });
  const { user } = await openAcme(engine);
  const asks = await screen.findByRole("region", { name: "Which version?" });

  await user.click(within(asks).getByRole("button", { name: "Skip" }));

  expect(await within(asks).findByRole("alert")).toBeVisible();
});

it("dismissing a chat question does not flash Stop while task.list refetches", async () => {
  const engine = new FakeEngine();
  waiting(engine, "t1", "acme", null);
  engine.handlers["task.questions"] = (_params, { answer }) =>
    answer({
      question_id: "q1",
      questions: [
        {
          question: "Which version?",
          options: ["Current", "Previous"],
          answer_kind: "choice",
          presentation: "question",
        },
      ],
    });
  let holdList = false;
  const heldLists: (() => void)[] = [];
  const defaultList = engine.handlers["task.list"];
  engine.handlers["task.list"] = (params, exchange) => {
    if (holdList) heldLists.push(() => defaultList(params, exchange));
    else defaultList(params, exchange);
  };
  const { user } = await openAcme(engine);
  const asks = await screen.findByRole("region", { name: "Which version?" });
  holdList = true;

  await user.click(within(asks).getByRole("button", { name: "Skip" }));

  await waitFor(() => expect(heldLists.length).toBeGreaterThan(0));
  expect(screen.queryByRole("button", { name: "Stop" })).toBeNull();
  await engineDoes(() => heldLists.splice(0).forEach((release) => release()));
});

it("disables question options while dismiss or subagent attention is in flight", async () => {
  const engine = new FakeEngine();
  engine.tasks.set("parent", {
    steps: [],
    id: "parent",
    session_id: "acme",
    instruction: "Draft the renewal",
    parent_id: null,
    status: "waiting",
    wait_reason: "children",
    result: "",
    stop_requested: false,
    iterations: 1,
    spent_usd: 0,
    reserved_usd: 0,
    created_at: 1,
    updated_at: 2,
  });
  waiting(engine, "child", "child-session", "parent");
  engine.handlers["task.questions"] = (_params, { answer }) =>
    answer({
      question_id: "child:v1",
      questions: [
        {
          question: "Which contract version?",
          options: ["Current", "Previous"],
          answer_kind: "choice",
          presentation: "question",
        },
      ],
    });
  let releaseAttention = () => {};
  engine.handlers["execution.attention"] = (_params, { answer }) => {
    releaseAttention = () => answer({ accepted: true });
  };
  const { user } = await openAcme(engine);
  const asks = await screen.findByRole("region", { name: "Which contract version?" });

  await user.click(within(asks).getByRole("button", { name: "Stop" }));

  await waitFor(() => expect(within(asks).getByRole("button", { name: "Current" })).toBeDisabled());
  await engineDoes(() => releaseAttention());
});

it("answering optional question Q1 does not hide subsequent optional question Q2 on the same task", async () => {
  const engine = new FakeEngine();
  engine.tasks.set("t1", {
    steps: [],
    id: "t1",
    session_id: "acme",
    instruction: "Research accounts",
    parent_id: null,
    status: "running",
    wait_reason: null,
    optional_question_id: "q2",
    result: "",
    stop_requested: false,
    iterations: 1,
    spent_usd: 0,
    reserved_usd: 0,
    created_at: 1,
    updated_at: 10,
  });
  engine.work.answeredQuestions.push({
    session: "acme",
    answered: {
      task_id: "t1",
      question_id: "q1",
      questions: [
        {
          question: "Which region?",
          options: ["US", "UK"],
          answer_kind: "choice",
          presentation: "question",
        },
      ],
      answers: ["US"],
      answered_at: 20,
    },
  });
  engine.handlers["task.questions"] = (_params, { answer }) =>
    answer({
      question_id: "q2",
      blocking: false,
      questions: [
        {
          question: "Which market?",
          options: ["Enterprise", "SMB"],
          answer_kind: "choice",
          presentation: "question",
        },
      ],
    });
  await openAcme(engine);

  expect(await screen.findByRole("region", { name: "Which market?" })).toBeVisible();
});

it("dismissing a subagent question settles it as Dismissed in the parent chat", async () => {
  const engine = new FakeEngine();
  engine.tasks.set("parent", {
    steps: [],
    id: "parent",
    session_id: "acme",
    instruction: "Draft the renewal",
    parent_id: null,
    status: "waiting",
    wait_reason: "children",
    result: "",
    stop_requested: false,
    iterations: 1,
    spent_usd: 0,
    reserved_usd: 0,
    created_at: 1,
    updated_at: 2,
  });
  waiting(engine, "child", "child-session", "parent");
  engine.handlers["task.questions"] = (_params, { answer }) =>
    answer({
      question_id: "child:v1",
      questions: [
        {
          question: "Which contract version?",
          options: ["Current", "Previous"],
          answer_kind: "choice",
          presentation: "question",
        },
      ],
    });
  engine.handlers["execution.attention"] = (_params, { answer }) => answer({ accepted: true });
  const { user } = await openAcme(engine);
  const asks = await screen.findByRole("region", { name: "Which contract version?" });

  await user.click(within(asks).getByRole("button", { name: "Stop" }));

  await waitFor(() =>
    expect(
      within(screen.getByRole("region", { name: "Which contract version?" })).getByRole("status"),
    ).toHaveTextContent("Dismissed"),
  );
});

it("answering a subagent question refreshes the parent chat's answered questions", async () => {
  const engine = new FakeEngine();
  engine.tasks.set("parent", {
    steps: [],
    id: "parent",
    session_id: "acme",
    instruction: "Draft the renewal",
    parent_id: null,
    status: "waiting",
    wait_reason: "children",
    result: "",
    stop_requested: false,
    iterations: 1,
    spent_usd: 0,
    reserved_usd: 0,
    created_at: 1,
    updated_at: 2,
  });
  waiting(engine, "child", "child-session", "parent");
  engine.handlers["task.questions"] = (_params, { answer }) =>
    answer({
      question_id: "child:v1",
      questions: [
        {
          question: "Which contract version?",
          options: ["Current", "Previous"],
          answer_kind: "choice",
          presentation: "question",
        },
      ],
    });
  engine.handlers["task.answer"] = (_params, { answer }) => answer({ accepted: true });
  const { user } = await openAcme(engine);
  const asks = await screen.findByRole("region", { name: "Which contract version?" });
  const before = engine
    .paramsSent("task.answered")
    .filter(({ session_id }) => session_id === "acme").length;

  await user.click(within(asks).getByRole("button", { name: "Current" }));

  await waitFor(() =>
    expect(
      engine.paramsSent("task.answered").filter(({ session_id }) => session_id === "acme").length,
    ).toBeGreaterThan(before),
  );
});

it("a failed task.questions read offers Try again and recovers the question", async () => {
  const engine = new FakeEngine();
  waiting(engine, "t1", "acme", null);
  let tries = 0;
  engine.handlers["task.questions"] = (_params, { answer, refuse }) => {
    tries += 1;
    if (tries === 1)
      return refuse({ code: RPC_ERROR_CODES.INTERNAL_ERROR, message: "Could not read." });
    answer({
      question_id: "q1",
      questions: [
        {
          question: "Which contract version?",
          options: ["Current", "Previous"],
          answer_kind: "choice",
          presentation: "question",
        },
      ],
    });
  };
  const { user } = await openAcme(engine);
  const card = await screen.findByRole("region", { name: "Question" });
  expect(within(card).getByRole("alert")).toHaveTextContent(
    "The question could not be read. Try again.",
  );

  await user.click(within(card).getByRole("button", { name: "Try again" }));

  expect(await screen.findByRole("region", { name: "Which contract version?" })).toBeVisible();
});

it("QuestionCard refetches task.questions when the engine reconnects", async () => {
  const engine = new FakeEngine();
  waiting(engine, "t1", "acme", null);
  let phase = 1;
  engine.handlers["task.questions"] = (_params, { answer }) =>
    answer({
      question_id: phase === 1 ? "q1" : "q2",
      questions: [
        {
          question: phase === 1 ? "Initial question?" : "Updated after reconnect?",
          options: ["Current", "Previous"],
          answer_kind: "choice",
          presentation: "question",
        },
      ],
    });
  await openAcme(engine);
  expect(await screen.findByRole("region", { name: "Initial question?" })).toBeVisible();

  phase = 2;
  await engineDoes(() => engine.drop());
  await engineDoes(() => window.dispatchEvent(new Event("online")));

  expect(await screen.findByRole("region", { name: "Updated after reconnect?" })).toBeVisible();
});

it("a required subagent question and an optional parent question together light neither and ignore global letter keys", async () => {
  const engine = new FakeEngine();
  engine.tasks.set("parent", {
    steps: [],
    id: "parent",
    session_id: "acme",
    instruction: "Draft the renewal",
    parent_id: null,
    status: "waiting",
    wait_reason: "children",
    optional_question_id: "opt-1",
    result: "",
    stop_requested: false,
    iterations: 1,
    spent_usd: 0,
    reserved_usd: 0,
    created_at: 1,
    updated_at: 2,
  });
  waiting(engine, "child", "child-session", "parent");
  engine.handlers["task.questions"] = ({ task_id }, { answer }) =>
    task_id === "parent"
      ? answer({
          question_id: "opt-1",
          blocking: false,
          questions: [
            {
              question: "Which market?",
              options: ["US", "UK"],
              answer_kind: "choice",
              presentation: "question",
            },
          ],
        })
      : answer({
          question_id: "child:v1",
          questions: [
            {
              question: "Which contract version?",
              options: ["Current", "Previous"],
              answer_kind: "choice",
              presentation: "question",
            },
          ],
        });
  const { user } = await openAcme(engine);
  const optionalCard = await screen.findByRole("region", { name: "Which market?" });
  const requiredCard = await screen.findByRole("region", { name: "Which contract version?" });

  expect(optionalCard.closest(".dotlight")).toBeNull();
  expect(requiredCard.closest(".dotlight")).toBeNull();
  messageBox().blur();
  await user.keyboard("a");
  expect(engine.calls).not.toContain("task.answer");
});

it("ignores Enter in AnswerBox during IME composition", async () => {
  const engine = new FakeEngine();
  waiting(engine, "t1", "acme", null);
  engine.handlers["task.questions"] = (_params, { answer }) =>
    answer({
      question_id: "q1",
      questions: [
        {
          question: "Anything Priya asked to change?",
          options: [],
          answer_kind: "text",
          presentation: "question",
        },
      ],
    });
  const { user } = await openAcme(engine);
  const asks = await screen.findByRole("region", { name: "Anything Priya asked to change?" });
  const box = within(asks).getByRole("textbox", { name: "Your answer" });
  await user.type(box, "東京");

  fireEvent.keyDown(box, { key: "Enter", isComposing: true });
  await engineDoes(() => undefined);

  expect(engine.calls).not.toContain("task.answer");
});

it("a read-only skipped question card reads Skipped without an interactive prompt", async () => {
  const user = userEvent.setup();
  render(
    <AnsweredQuestionCard
      id="t1"
      answered={{
        questions: [
          {
            question: "Which region?",
            options: ["India", "Europe"],
            answer_kind: "choice",
            presentation: "question",
          },
        ],
        answers: ["skipped"],
      }}
    />,
  );
  await user.click(screen.getByRole("button", { name: "Show the card" }));

  expect(screen.getByText("Skipped.")).toBeVisible();
  expect(screen.queryByText(/Pick one to answer it after all/)).toBeNull();
});
