// Atlas's questions as one card inside its answer, answered as the user's next message or through
// task.answer.
import { screen, waitFor, within } from "@testing-library/react";
import { expect, it } from "vitest";
import type { AskedQuestion, TaskView } from "../../src/contract/generated";
import { FakeEngine } from "./fake-engine";
import { openMainWindow } from "./open-main-window";
import { setPressUndoMs } from "../../src/renderer/store/voice";
import { engineDoes, messageBox, openFromRail, sessionLog } from "./open-session";
import { sayTurn } from "./fake-turn-states";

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
  expect(options.map((option) => option.textContent)).toEqual(["ACurrent", "BPrevious"]);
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

it("the lit question takes its letter keys from anywhere but a box with words in it", async () => {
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
  await user.keyboard("The b");
  expect(messageBox()).toHaveValue("The b");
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

it("one question: the next letter goes to the user's own words, and Answer sends them", async () => {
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
  within(asks).getByRole("button", { name: "Yes" }).focus();
  await user.keyboard("c");
  const box = within(asks).getByRole("textbox", { name: "Your answer" });
  expect(box).toHaveFocus();
  expect(box).toHaveValue("");
  expect(within(asks).queryByRole("button", { name: "Answer" })).toBeNull();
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
  expect(within(asks).getByRole("textbox", { name: "Your answer" })).toBeInTheDocument();
  expect(picker.closest("label")).toHaveTextContent("Drop a file here, or choose one");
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
  expect(within(asks).getByRole("textbox", { name: "Your answer" })).toHaveAttribute(
    "placeholder",
    "Something else…",
  );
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
  expect(within(asks).queryByPlaceholderText("Something else…")).toBeNull();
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
  await user.type(within(asks).getByRole("textbox", { name: "Or write your own answer" }), "Later");
  expect(keys()).toEqual(["Answer", "Skip"]);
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

it("Escape takes back an answer still waiting to go before it stops Atlas", async () => {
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
  setPressUndoMs(60_000);
  const current = within(asks).getByRole("button", { name: "Current" });
  await user.click(current);
  expect(current).toHaveAttribute("aria-pressed", "true");
  await user.click(messageBox());
  await user.keyboard("{Escape}");
  expect(current).toHaveAttribute("aria-pressed", "false");
  expect(engine.calls).not.toContain("task.answer");
});

const VERSIONS = {
  question: "Which contract version?",
  options: ["Current", "Previous"],
  answer_kind: "choice" as const,
  presentation: "question" as const,
};

async function askedInChat(questions: AskedQuestion[]) {
  const engine = new FakeEngine();
  waiting(engine, "t1", "acme", null);
  engine.handlers["task.questions"] = (_params, { answer }) =>
    answer({ question_id: "q1", questions });
  const page = await openAcme(engine);
  const asks = await screen.findByRole("region", { name: questions[0]?.question ?? "" });
  setPressUndoMs(60_000);
  return { ...page, engine, asks: within(asks) };
}

it("with the message box empty a letter answers, and a longer word is a message", async () => {
  const { user, asks } = await askedInChat([VERSIONS]);
  const current = asks.getByRole("button", { name: "Current" });
  await user.click(messageBox());
  await user.keyboard("a");
  expect(messageBox()).toHaveValue("");
  expect(current).toHaveAttribute("aria-pressed", "true");
  await user.keyboard("lso ask Priya");
  expect(messageBox()).toHaveValue("also ask Priya");
  expect(current).toHaveAttribute("aria-pressed", "false");
});

it("Return in the empty box sends the answer waiting, and the box keeps the keyboard", async () => {
  const { user, engine, asks } = await askedInChat([VERSIONS]);
  await user.click(messageBox());
  await user.keyboard("b");
  expect(asks.getByRole("button", { name: "Previous" })).toHaveAttribute("aria-pressed", "true");
  await user.keyboard("{Enter}");
  expect((await engine.nextRun()).prompt).toBe("Previous");
  expect(messageBox()).toHaveFocus();
});

it("an answer sent from its card gives the keyboard to the message box", async () => {
  const { user, engine, asks } = await askedInChat([VERSIONS]);
  await user.click(asks.getByRole("button", { name: "Current" }));
  await user.click(asks.getByRole("button", { name: "Send now" }));
  await engine.nextRun();
  await waitFor(() => expect(messageBox()).toHaveFocus());
});

it("several questions: a sentence on the card is the first question's, whatever its letters answered", async () => {
  const { user, asks } = await askedInChat([
    { ...VERSIONS, question: "Which region?", options: ["Asia", "Europe", "Africa"] },
    { ...VERSIONS, question: "Which segment?", options: ["Enterprise", "Mid-market"] },
  ]);
  asks.getByRole("button", { name: "Asia" }).focus();
  await user.keyboard("Canada");
  expect(asks.getByText("1 of 2")).toBeInTheDocument();
  expect(asks.getByRole("textbox", { name: "Your answer" })).toHaveValue("Canada");
  expect(asks.getByRole("button", { name: "Africa" })).toHaveAttribute("aria-pressed", "false");
});

it("shows Atlas at work as soon as the answer goes, and not once the answer is refused", async () => {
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
  let decide: (accepted: boolean) => void = () => undefined;
  engine.handlers["task.answer"] = (_params, { answer }) => {
    decide = (accepted) => answer({ accepted });
  };
  const { user } = await openAcme(engine);
  await engineDoes(() => sayTurn(engine, "acme", { state: "waiting", on: "answer" }));
  const working = () => screen.queryByRole("status", { name: /working on it|Atlas is working/ });
  const asks = await screen.findByRole("region", { name: "Which contract version?" });
  expect(working()).toBeNull();
  await user.click(within(asks).getByRole("button", { name: "Current" }));
  await waitFor(() => expect(working()).toBeVisible());
  await engineDoes(() => decide(false));
  await waitFor(() => expect(working()).toBeNull());
});
