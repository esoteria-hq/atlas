// Files on a card's question from Atlas's own work: sent with the answer, after a reload too,
// taken back before it goes, and offered only when the question asks for a file.
import { screen, within, waitFor } from "@testing-library/react";
import { expect, it } from "vitest";
import { FakeEngine } from "./fake-engine";
import { openMainWindow, railTo, shownCard } from "./open-main-window";
import { atlasWork } from "./fake-atlas-work";

const region = async (name: string | RegExp) => within(await shownCard(name));

const pricingQuestion = (engine: FakeEngine) =>
  atlasWork(
    engine,
    "pilot-file",
    {
      title: "Pilot pricing needed",
      needs_you: true,
      origin: { kind: "event", id: "pilot" },
    },
    { status: "waiting", wait_reason: "answer", result: "" },
  );

it.each([false, true])("submits a question file after reload=%s", async (reloaded) => {
  const engine = new FakeEngine();
  pricingQuestion(engine);
  engine.handlers["task.questions"] = (_params, { answer }) =>
    answer({
      question_id: "pricing-question",
      accepts_files: true,
      files: reloaded
        ? [
            {
              id: "mf-kept",
              name: "pricing.txt",
              size: 8,
              media_type: "text/plain",
            },
          ]
        : [],
      questions: [
        {
          question: "Can you provide the pilot pricing file?",
          options: [],
          answer_kind: "file" as const,
          presentation: "question",
        },
      ],
    });
  const answers: unknown[] = [];
  engine.handlers["task.answer"] = (params, { answer }) => {
    answers.push(params);
    answer({ accepted: true });
  };
  const { user } = await openMainWindow({ engine });
  expect(await screen.findByText("Atlas is stopped on 1 thing.")).toBeVisible();
  expect(await screen.findByText("Can you provide the pilot pricing file?")).toBeVisible();
  await railTo(user, /^Needs you/);
  const card = await region("Can you provide the pilot pricing file?");
  if (!reloaded) {
    await user.upload(
      await card.findByLabelText("Files for this question"),
      new File(["12 seats"], "pricing.txt", { type: "text/plain" }),
    );
  }
  expect(await card.findByText("pricing.txt")).toBeInTheDocument();
  await user.click(card.getByRole("button", { name: "Answer" }));
  await waitFor(() => expect(answers).toHaveLength(1));
  expect(answers).toEqual([
    {
      task_id: "pilot-file",
      question_id: "pricing-question",
      text: "Use the attached files for this question.",
      file_ids: [reloaded ? "mf-kept" : "mf-1"],
    },
  ]);
  if (!reloaded) {
    expect(
      engine.requests.find((request) => request.method === "message_file.start")?.params,
    ).toMatchObject({
      task_id: "pilot-file",
      question_id: "pricing-question",
      session_id: "job-pilot-file",
    });
  } else {
    expect(engine.calls).not.toContain("message_file.start");
  }
  expect(engine.calls).not.toContain("prompt.submit");
});

it("takes a file back from a card question before the answer goes", async () => {
  const engine = new FakeEngine();
  pricingQuestion(engine);
  let pending = [
    { id: "mf-kept", name: "pricing.txt", size: 8, media_type: "text/plain" },
    {
      id: "mf-wrong",
      name: "old-pricing.txt",
      size: 8,
      media_type: "text/plain",
    },
  ];
  engine.handlers["task.questions"] = (_params, { answer }) =>
    answer({
      question_id: "pricing-question",
      accepts_files: true,
      files: pending,
      questions: [
        {
          question: "Can you provide the pilot pricing file?",
          options: [],
          answer_kind: "file" as const,
          presentation: "question",
        },
      ],
    });
  const removals: unknown[] = [];
  engine.handlers["message_file.remove"] = (params, { answer }) => {
    removals.push(params);
    pending = pending.filter((file) => file.id !== params.file_id);
    answer({ removed: true });
  };
  const answers: unknown[] = [];
  engine.handlers["task.answer"] = (params, { answer }) => {
    answers.push(params);
    answer({ accepted: true });
  };
  const { user } = await openMainWindow({ engine });
  await railTo(user, /^Needs you/);
  const card = await region("Can you provide the pilot pricing file?");
  await user.click(await card.findByRole("button", { name: "Remove old-pricing.txt" }));
  await waitFor(() => expect(card.queryByText("old-pricing.txt")).not.toBeInTheDocument());
  expect(removals).toEqual([
    {
      task_id: "pilot-file",
      question_id: "pricing-question",
      file_id: "mf-wrong",
    },
  ]);
  await user.click(card.getByRole("button", { name: "Answer" }));
  await waitFor(() => expect(answers).toHaveLength(1));
  expect(answers[0]).toMatchObject({ file_ids: ["mf-kept"] });
});

it("a card question Atlas asks as a choice offers no files: only one asked for a file does", async () => {
  const engine = new FakeEngine();
  pricingQuestion(engine);
  engine.handlers["task.questions"] = (_params, { answer }) =>
    answer({
      question_id: "upgrade-question",
      accepts_files: true,
      files: [],
      questions: [
        {
          question: "Keep the tester channel by upgrading Slack?",
          options: ["Yes, I'll upgrade", "No, leave it"],
          answer_kind: "choice" as const,
          presentation: "question",
        },
      ],
    });
  const { user } = await openMainWindow({ engine });
  await railTo(user, /^Needs you/);
  const card = await region("Keep the tester channel by upgrading Slack?");
  expect(card.queryByLabelText("Files for this question")).toBeNull();
  expect(card.queryByText(/Attach/)).toBeNull();
});

it("files already attached show with Remove on a choice question, with no picker to add more", async () => {
  const engine = new FakeEngine();
  pricingQuestion(engine);
  engine.handlers["task.questions"] = (_params, { answer }) =>
    answer({
      question_id: "pricing-question",
      accepts_files: true,
      files: [
        {
          id: "mf-kept",
          name: "pricing.txt",
          size: 8,
          media_type: "text/plain",
        },
      ],
      questions: [
        {
          question: "Use the pricing file you sent?",
          options: ["Yes", "No"],
          answer_kind: "choice" as const,
          presentation: "question",
        },
      ],
    });
  const { user } = await openMainWindow({ engine });
  await railTo(user, /^Needs you/);
  const card = await region("Use the pricing file you sent?");
  expect(await card.findByText("pricing.txt")).toBeInTheDocument();
  expect(card.getByRole("button", { name: "Remove pricing.txt" })).toBeInTheDocument();
  expect(card.queryByLabelText("Files for this question")).toBeNull();
});
