// Atlas's questions as one card inside its answer, answered as the user's next message or through
// task.answer.
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { expect, it } from "vitest";
import { RPC_ERROR_CODES, type TaskView } from "../../src/contract/generated";
import { AnsweredQuestionCard } from "../../src/renderer/app/cards/QuestionCard";
import { FakeEngine } from "./fake-engine";
import { openMainWindow } from "./open-main-window";
import userEvent from "@testing-library/user-event";
import { engineDoes, messageBox, openFromRail, sessionLog } from "./open-session";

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

const keysOf = (card: HTMLElement) => {
  const options = within(card).queryByRole("group");
  return within(card)
    .getAllByRole("button")
    .filter((key) => !options?.contains(key))
    .map((key) => key.textContent);
};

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

it("one question: a card in the answer above its keys; a click on a lettered option answers at once", async () => {
  const engine = new FakeEngine();
  waiting(engine, "t1", "acme", null);
  engine.handlers["task.questions"] = (_params, { answer }) =>
    answer({
      question_id: "q1",
      questions: [
        {
          question: "Which contract version?",
          options: ["Current", "Previous"],
          answer_kind: "choice" as const,
          presentation: "widget",
        },
      ],
    });
  const { user } = await openAcme(engine);
  const asks = await screen.findByRole("region", { name: "Which contract version?" });
  expect(within(asks).getByText("Which contract version?")).toBeInTheDocument();
  expect(within(asks).queryByText(/of 1/)).toBeNull();
  expect(within(asks).queryByText("Answer")).toBeNull();
  expect(within(asks).queryByText("Question")).toBeNull();
  expect(asks.closest(".dotlight")).not.toBeNull();
  const reply = asks.closest("article[data-role='atlas']") as HTMLElement;
  expect(within(reply).getByText("Which version should it follow?")).toBeInTheDocument();
  const copy = within(reply).getByRole("button", { name: /copy/i });
  expect(asks.compareDocumentPosition(copy) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  expect(screen.queryByRole("region", { name: "Task progress" })).toBeNull();

  const options = within(within(asks).getByRole("group")).getAllByRole("button");
  expect(options.map((option) => option.textContent)).toEqual([
    "ACurrent",
    "BPrevious",
    "CSomething else…",
  ]);
  expect(
    within(asks)
      .getAllByRole("button")
      .map((key) => key.textContent),
  ).not.toContain("Answer");
  await user.click(within(asks).getByRole("button", { name: "Current" }));
  const run = await engine.nextRun();
  expect(run.prompt).toBe("Current");
  expect(engine.calls).toContain("task.answer");
  expect(engine.calls).not.toContain("prompt.submit");
});

it("the lit question takes its letter keys from anywhere but a box the user types in", async () => {
  const engine = new FakeEngine();
  waiting(engine, "t1", "acme", null);
  engine.handlers["task.questions"] = (_params, { answer }) =>
    answer({
      question_id: "q1",
      questions: [
        {
          question: "Which contract version?",
          options: ["Current", "Previous"],
          answer_kind: "choice" as const,
          presentation: "widget",
        },
      ],
    });
  const { user } = await openAcme(engine);
  const asks = await screen.findByRole("region", { name: "Which contract version?" });
  expect(asks.closest(".dotlight")).not.toBeNull();
  await user.click(messageBox());
  await user.keyboard("b");
  expect(messageBox()).toHaveValue("b");
  expect(engine.calls).not.toContain("task.answer");
  await user.clear(messageBox());
  messageBox().blur();
  await user.keyboard("b");
  const run = await engine.nextRun();
  expect(run.prompt).toBe("Previous");
});

it("several questions: one at a time, Back, Skip and Next to move, then Done answers them in one message", async () => {
  const engine = new FakeEngine();
  waiting(engine, "t1", "acme", null);
  engine.handlers["task.questions"] = (_params, { answer }) =>
    answer({
      question_id: "q1",
      questions: [
        {
          question: "Which region?",
          options: ["India", "Europe"],
          answer_kind: "choice" as const,
          presentation: "question",
        },
        {
          question: "Which segment?",
          options: ["Enterprise", "Startup"],
          answer_kind: "choice" as const,
          presentation: "question",
        },
        {
          question: "How?",
          options: ["Email", "Slack"],
          answer_kind: "choice" as const,
          presentation: "question",
        },
      ],
    });
  const { user } = await openAcme(engine);
  const asks = await screen.findByRole("region", { name: "Which region?" });
  expect(within(asks).getByText("1 of 3")).toBeInTheDocument();
  expect(within(asks).queryByRole("button", { name: "Previous question" })).toBeNull();
  expect(within(asks).getByRole("button", { name: "Back" })).toBeDisabled();
  await user.click(within(asks).getByRole("button", { name: "Next" }));
  expect(within(asks).getByText("Which segment?")).toBeInTheDocument();
  await user.click(within(asks).getByRole("button", { name: "Back" }));
  await user.click(within(asks).getByRole("button", { name: "India" }));
  expect(within(asks).getByText("2 of 3")).toBeInTheDocument();
  await user.click(within(asks).getByRole("button", { name: "Back" }));
  expect(within(asks).getByRole("button", { name: "India" })).toHaveAttribute(
    "aria-pressed",
    "true",
  );
  await user.click(within(asks).getByRole("button", { name: "Next" }));
  await user.click(within(asks).getByRole("button", { name: "Skip" }));
  expect(within(asks).getByText("3 of 3")).toBeInTheDocument();
  expect(within(asks).queryByRole("button", { name: "Next" })).toBeNull();
  expect(within(asks).getByRole("button", { name: "Done" })).toHaveClass("btn-primary");
  expect(engine.calls).not.toContain("prompt.submit");
  await user.click(within(asks).getByRole("button", { name: "Something else…" }));
  await user.type(within(asks).getByRole("textbox", { name: "Your answer" }), "A call{Enter}");
  const run = await engine.nextRun();
  expect(run.prompt).toBe("Which region?: India\nWhich segment?: skipped\nHow?: A call");
});

it("several questions: Done waits until each is answered or skipped", async () => {
  const engine = new FakeEngine();
  waiting(engine, "t1", "acme", null);
  engine.handlers["task.questions"] = (_params, { answer }) =>
    answer({
      question_id: "q1",
      questions: [
        {
          question: "Which region?",
          options: ["India", "Europe"],
          answer_kind: "choice" as const,
          presentation: "question",
        },
        {
          question: "Which segment?",
          options: ["Enterprise", "Startup"],
          answer_kind: "choice" as const,
          presentation: "question",
        },
      ],
    });
  const { user } = await openAcme(engine);
  const asks = await screen.findByRole("region", { name: "Which region?" });
  await user.click(within(asks).getByRole("button", { name: "Next" }));
  within(asks).getByRole("button", { name: "Startup" }).focus();
  await user.keyboard("b");
  expect(within(asks).getByRole("button", { name: "Startup" })).toHaveAttribute(
    "aria-pressed",
    "true",
  );
  await user.click(within(asks).getByRole("button", { name: "Done" }));
  expect(engine.calls).not.toContain("prompt.submit");
  expect(within(asks).getByText("Which region?")).toBeInTheDocument();
  await user.click(within(asks).getByRole("button", { name: "Europe" }));
  await user.click(within(asks).getByRole("button", { name: "Done" }));
  const run = await engine.nextRun();
  expect(run.prompt).toBe("Which region?: Europe\nWhich segment?: Startup");
});

it("one question: Something else opens the user's own words, and Answer sends them", async () => {
  const engine = new FakeEngine();
  waiting(engine, "t1", "acme", null);
  engine.handlers["task.questions"] = (_params, { answer }) =>
    answer({
      question_id: "q1",
      questions: [
        {
          question: "Send it from dana@northwind.io?",
          options: ["Yes", "No"],
          answer_kind: "choice" as const,
          presentation: "question",
        },
      ],
    });
  const { user } = await openAcme(engine);
  const asks = await screen.findByRole("region", { name: "Send it from dana@northwind.io?" });
  expect(within(asks).queryByRole("textbox")).toBeNull();
  within(asks).getByRole("button", { name: "Yes" }).focus();
  await user.keyboard("c");
  const box = within(asks).getByRole("textbox", { name: "Your answer" });
  expect(box).toHaveFocus();
  expect(within(asks).getByRole("button", { name: "Answer" })).toBeDisabled();
  await user.type(box, "From my Gmail");
  expect(engine.calls).not.toContain("task.answer");
  await user.click(within(asks).getByRole("button", { name: "Answer" }));
  const run = await engine.nextRun();
  expect(run.prompt).toBe("From my Gmail");
});

it("a question answered with a file offers a picker, and the file goes with the answer", async () => {
  const engine = new FakeEngine();
  waiting(engine, "t1", "acme", null);
  engine.handlers["task.questions"] = (_params, { answer }) =>
    answer({
      question_id: "q1",
      questions: [
        {
          question: "Which pricing sheet?",
          options: [],
          answer_kind: "file" as const,
          presentation: "question",
        },
      ],
    });
  const { user } = await openAcme(engine);
  const asks = await screen.findByRole("region", { name: "Which pricing sheet?" });
  const picker = within(asks).getByLabelText("Files for this question");
  expect(picker.closest("label")?.parentElement).toContainElement(
    within(asks).getByRole("textbox", { name: "Your answer" }),
  );
  expect(within(asks).queryByText("Attach files for this question")).toBeNull();
  expect(picker.closest("label")?.querySelector("[data-icon]")).toHaveAttribute(
    "data-icon",
    "clip",
  );

  await user.upload(
    picker,
    new File(["x".repeat(2048)], "pricing.xlsx", { type: "application/vnd.ms-excel" }),
  );
  expect(await within(asks).findByText("pricing.xlsx")).toBeInTheDocument();
  await user.click(within(asks).getByRole("button", { name: "Answer" }));

  const run = await engine.nextRun();
  expect(run.prompt).toBe("Use the attached files for this question.");
  const submitted = engine.requests.find((request) => request.method === "task.answer");
  expect(submitted?.params).toMatchObject({ task_id: "t1", file_ids: ["mf-1"] });
});

it("a question answered by a choice or in words offers no file picker in a chat", async () => {
  const engine = new FakeEngine();
  waiting(engine, "t1", "acme", null);
  engine.handlers["task.questions"] = (_params, { answer }) =>
    answer({
      question_id: "q1",
      questions: [
        {
          question: "Which version?",
          options: ["Current", "Old"],
          answer_kind: "choice" as const,
          presentation: "question",
        },
      ],
    });
  await openAcme(engine);
  const asks = await screen.findByRole("region", { name: "Which version?" });

  expect(within(asks).queryByLabelText("Files for this question")).toBeNull();
  await userEvent.click(within(asks).getByRole("button", { name: "Something else…" }));
  const box = within(asks).getByRole("textbox", { name: "Your answer" });
  expect(box.parentElement?.querySelector("[data-icon]")).toHaveAttribute("data-icon", "pen");
});

it("a question with no options asks for the rep's answer in their own words", async () => {
  const engine = new FakeEngine();
  waiting(engine, "t1", "acme", null);
  engine.handlers["task.questions"] = (_params, { answer }) =>
    answer({
      question_id: "q1",
      questions: [
        {
          question: "Anything Priya asked to change?",
          options: [],
          answer_kind: "text" as const,
          presentation: "question",
        },
      ],
    });
  const { user } = await openAcme(engine);
  const asks = await screen.findByRole("region", { name: "Anything Priya asked to change?" });
  expect(within(asks).queryByRole("group")).toBeNull();
  expect(within(asks).queryByRole("button", { name: "Something else…" })).toBeNull();
  await user.type(within(asks).getByRole("textbox", { name: "Your answer" }), "The start date");
  await user.click(within(asks).getByRole("button", { name: "Answer" }));
  const run = await engine.nextRun();
  expect(run.prompt).toBe("The start date");
});

it("one question: no Answer for a pick; a quiet Skip lets it go", async () => {
  const engine = new FakeEngine();
  waiting(engine, "t1", "acme", null);
  engine.handlers["task.questions"] = (_params, { answer }) =>
    answer({
      question_id: "q1",
      questions: [
        {
          question: "Send it from dana@northwind.io?",
          options: ["Yes", "No"],
          answer_kind: "choice" as const,
          presentation: "widget",
        },
      ],
    });
  const { user } = await openAcme(engine);
  const asks = await screen.findByRole("region", { name: "Send it from dana@northwind.io?" });
  const keys = () => keysOf(asks);
  expect(keys()).toEqual(["Skip"]);
  await user.click(within(asks).getByRole("button", { name: "Something else…" }));
  expect(keys()).toEqual(["Skip", "Answer"]);
});

it("several questions: Back and Skip sit before Next, the main key rightmost, Done on the last", async () => {
  const engine = new FakeEngine();
  waiting(engine, "t1", "acme", null);
  engine.handlers["task.questions"] = (_params, { answer }) =>
    answer({
      question_id: "q1",
      questions: [
        {
          question: "Which region?",
          options: ["India", "Europe"],
          answer_kind: "choice" as const,
          presentation: "question",
        },
        {
          question: "Which segment?",
          options: ["Enterprise"],
          answer_kind: "choice" as const,
          presentation: "question",
        },
      ],
    });
  const { user } = await openAcme(engine);
  const asks = await screen.findByRole("region", { name: "Which region?" });
  expect(keysOf(asks)).toEqual(["Dismiss", "Back", "Skip", "Next"]);
  await user.click(within(asks).getByRole("button", { name: "Next" }));
  expect(keysOf(asks)).toEqual(["Dismiss", "Back", "Skip", "Done"]);
});

it("a subagent's question is answered through its task", async () => {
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
  engine.handlers["task.questions"] = ({ task_id }, { answer }) =>
    answer({
      question_id: `${task_id}:v1`,
      questions: [
        {
          question: "Which contract version?",
          options: ["Current", "Previous"],
          answer_kind: "choice" as const,
          presentation: "question",
        },
      ],
    });
  const replies: unknown[] = [];
  engine.handlers["task.answer"] = (params, { answer }) => {
    replies.push(params);
    answer({ accepted: true });
  };
  const { user } = await openAcme(engine);
  const asks = await screen.findByRole("region", { name: "Which contract version?" });
  expect(within(asks).getByText("Compare renewal dates")).toBeInTheDocument();
  await user.click(within(asks).getByRole("button", { name: "Previous" }));
  await waitFor(() =>
    expect(replies).toEqual([
      { task_id: "child", text: "Previous", question_id: "child:v1", answers: ["Previous"] },
    ]),
  );
  expect(engine.calls).not.toContain("prompt.submit");
});

it("two questions waiting: neither wears the dot light, since words said answer neither", async () => {
  const engine = new FakeEngine();
  waiting(engine, "t1", "acme", null);
  waiting(engine, "t2", "acme", "t1");
  engine.handlers["task.questions"] = ({ task_id }, { answer }) =>
    answer({
      question_id: `${task_id}:v1`,
      questions: [
        {
          question: task_id === "t1" ? "Which contract version?" : "Which renewal date?",
          options: ["Current", "Previous"],
          answer_kind: "choice" as const,
          presentation: "question",
        },
      ],
    });
  await openAcme(engine);
  const own = await screen.findByRole("region", { name: "Which contract version?" });
  const helper = await screen.findByRole("region", { name: "Which renewal date?" });
  expect(own.closest(".dotlight")).toBeNull();
  expect(helper.closest(".dotlight")).toBeNull();
});

it("an optional question stays answerable while Atlas continues its chat research", async () => {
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
  engine.handlers["task.answer"] = (_params, { answer }) => answer({ accepted: true });
  const { user } = await openAcme(engine);
  const run = engine.continueElsewhere("acme");
  await engineDoes(() => run.delta("I am comparing relevant roles."));
  const asks = await screen.findByRole("region", { name: "Which market?" });
  expect(within(asks).getByText("Research continues while you answer")).toBeVisible();
  await user.click(within(asks).getByRole("button", { name: "UK" }));
  await waitFor(() =>
    expect(engine.requests.find((request) => request.method === "task.answer")?.params).toEqual({
      task_id: "t1",
      question_id: "market",
      text: "UK",
      answers: ["UK"],
    }),
  );
  expect(engine.calls).not.toContain("prompt.submit");
  expect(engine.calls).not.toContain("session.interrupt");
}, 15000);

it("keeps an optional answer draft when the same question outlives the research run", async () => {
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
        { question: "Which market?", options: [], answer_kind: "file", presentation: "question" },
      ],
    });
  const { user } = await openAcme(engine);
  const asks = await screen.findByRole("region", { name: "Which market?" });
  const input = within(asks).getByRole("textbox");
  await user.type(input, "UK, with remote options");
  await user.upload(
    within(asks).getByLabelText("Files for this question"),
    new File(["updated cv"], "cv.txt", { type: "text/plain" }),
  );
  await within(asks).findByRole("button", { name: "Remove cv.txt" });
  const run = engine.continueElsewhere("acme");
  await engineDoes(() => {
    engine.tasks.set("t1", {
      ...task,
      status: "completed",
      wait_reason: null,
      optional_question_id: "market",
      updated_at: 3,
    });
    run.complete("Here are the first results.");
  });
  await waitFor(() => expect(screen.getByText("Answer when convenient")).toBeVisible());
  expect(
    within(screen.getByRole("region", { name: "Which market?" })).getByRole("textbox"),
  ).toHaveValue("UK, with remote options");
  expect(
    within(screen.getByRole("region", { name: "Which market?" })).getByRole("button", {
      name: "Remove cv.txt",
    }),
  ).toBeVisible();
}, 15000);

it("a choose-all-that-apply question sends every pick, one per line; a destructive option reads red; Dismiss lets Atlas carry on", async () => {
  const engine = new FakeEngine();
  waiting(engine, "t1", "acme", null);
  engine.handlers["task.questions"] = (_params, { answer }) =>
    answer({
      question_id: "q1",
      questions: [
        {
          question: "Which accounts get the follow-up?",
          options: ["Northwind", "Halcyon Labs", "Drop them all"],
          answer_kind: "choice" as const,
          multi_select: true,
          danger: "Drop them all",
          presentation: "question",
        },
      ],
    });
  const { user } = await openAcme(engine);
  const asks = await screen.findByRole("region", { name: "Which accounts get the follow-up?" });

  expect(within(asks).getByText("Choose all that apply")).toBeInTheDocument();
  expect(within(asks).getByText("Drop them all")).toHaveClass("text-warn");
  expect(within(asks).getByRole("button", { name: "Done" })).toBeDisabled();
  await user.click(within(asks).getByRole("button", { name: "Northwind" }));
  await user.click(within(asks).getByRole("button", { name: "Halcyon Labs" }));
  for (const name of ["Northwind", "Halcyon Labs"])
    expect(within(asks).getByRole("button", { name })).toHaveAttribute("aria-pressed", "true");
  expect(within(asks).getByRole("button", { name: "Drop them all" })).toHaveAttribute(
    "aria-pressed",
    "false",
  );

  await user.click(within(asks).getByRole("button", { name: "Skip" }));
  await waitFor(() => expect(engine.calls).toContain("task.dismiss_question"));
});

it.each(["letter keys", "spoken options"])(
  "a multi-select question keeps choices from %s until the user submits them",
  async (input) => {
    const engine = new FakeEngine();
    waiting(engine, "t1", "acme", null);
    engine.handlers["task.questions"] = (_params, { answer }) =>
      answer({
        question_id: "q1",
        questions: [
          {
            question: "Which accounts get the follow-up?",
            options: ["Northwind", "Halcyon Labs", "Acme"],
            answer_kind: "choice",
            multi_select: true,
            presentation: "question",
          },
        ],
      });
    const { user, say } = await openAcme(engine);
    const asks = await screen.findByRole("region", { name: "Which accounts get the follow-up?" });
    const northwind = within(asks).getByRole("button", { name: "Northwind" });
    await user.click(northwind);
    if (input === "letter keys") await user.keyboard("abc");
    else {
      await say("Northwind");
      await say("Halcyon Labs");
      await say("Acme");
    }
    expect(northwind).toHaveAttribute("aria-pressed", "false");
    expect(within(asks).getByRole("button", { name: "Halcyon Labs" })).toHaveAttribute(
      "aria-pressed",
      "true",
    );
    expect(engine.calls).not.toContain("task.answer");
    if (input === "letter keys")
      await user.click(within(asks).getByRole("button", { name: "Done" }));
    else {
      await say("Done");
      expect(engine.calls).toContain("task.answer");
      expect(within(asks).queryByRole("button", { name: "Undo" })).toBeNull();
    }
    const run = await engine.nextRun();
    expect(run.prompt).toBe("Halcyon Labs\nAcme");
    if (input === "spoken options")
      expect(
        engine.requests.filter((request) => request.method === "task.answer").map((r) => r.params),
      ).toEqual([
        {
          task_id: "t1",
          question_id: "q1",
          text: "Halcyon Labs\nAcme",
          by: "spoken",
          answers: ["Halcyon Labs\nAcme"],
        },
      ]);
  },
);

it("reads the chat's answered questions again when Atlas answers after a drop", async () => {
  const engine = new FakeEngine();
  await openAcme(engine);
  const reads = () =>
    engine.paramsSent("task.answered").filter(({ session_id }) => session_id === "acme").length;
  await waitFor(() => expect(reads()).toBe(1));

  await engineDoes(() => engine.drop());
  await engineDoes(() => window.dispatchEvent(new Event("online")));

  await waitFor(() => expect(reads()).toBeGreaterThan(1));
});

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
