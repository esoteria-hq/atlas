import { act, fireEvent, screen, within } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import type { RoutineReadResult } from "../../src/contract/generated";
import { FakeEngine } from "./fake-engine";
import { openMainWindow, railTo } from "./open-main-window";

it("only reads a canceled suggestion draft again after an edit or an explicit read", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  const engine = new FakeEngine();
  engine.work.suggestions = [
    {
      id: "week-ahead",
      area: "operations",
      name: "Week ahead",
      what: "lays out your coming week",
      cadence: "every Sunday at 6 pm",
      evidence: "You have meetings next week.",
      instruction: "Lay out my coming week",
      schedule: "0 18 * * 0",
    },
    {
      id: "replies-i-owe",
      area: "operations",
      name: "Replies I owe",
      what: "finds replies you owe",
      cadence: "every weekday at 8 am",
      evidence: "People are waiting for replies.",
      instruction: "Find the replies I owe",
      schedule: "0 8 * * 1-5",
    },
  ];
  engine.handlers["routine.read"] = ({ sentence }, { answer }) => {
    const friday = sentence.includes("Friday");
    answer({
      name: "Week ahead",
      task: "Lay out my coming week",
      description: "Lays out your coming week.",
      schedule_said: friday ? "Every Friday at 4 pm" : "Every Tuesday at 2 pm",
      trigger: { kind: "schedule", cron: friday ? "0 16 * * 5" : "0 14 * * 2" },
    });
  };
  const settleRead = () => act(() => vi.advanceTimersByTimeAsync(1_000));
  const reads = () => engine.paramsSent("routine.read").map(({ sentence }) => sentence);
  const { user } = await openMainWindow({ engine });
  await railTo(user, "Routines");
  const drawer = async (name: string) => {
    const offer = await screen.findByRole("article", { name });
    await user.click(within(offer).getByRole("button", { name: "Change it first" }));
    const dialog = within(await screen.findByRole("dialog", { name: "New routine" }));
    const words = await dialog.findByRole("textbox", { name: "What should Atlas do, and when?" });
    return {
      dialog,
      words,
      cancel: () => user.click(dialog.getByRole("button", { name: "Cancel" })),
    };
  };

  const untouched = await drawer("Week ahead");
  expect(untouched.words).toHaveValue("Every Sunday at 6 pm, lay out my coming week");
  expect(untouched.dialog.getByText("Every Sunday at 6 pm")).toBeVisible();
  await settleRead();
  expect(reads()).toEqual([]);

  const friday = "Every Friday at 4 pm, lay out my coming week";
  fireEvent.change(untouched.words, { target: { value: friday } });
  await settleRead();
  expect(untouched.dialog.getByText("Every Friday at 4 pm")).toBeVisible();
  await untouched.cancel();

  const reopened = await drawer("Week ahead");
  expect(reopened.words).toHaveValue(friday);
  await settleRead();
  expect(reads()).toEqual([friday]);
  expect(reopened.dialog.getByText("Every Friday at 4 pm")).toBeVisible();
  expect(reopened.dialog.getByRole("button", { name: "Create routine" })).toBeEnabled();

  const tuesday = "Every Tuesday at 2 pm, lay out my coming week";
  fireEvent.change(reopened.words, { target: { value: tuesday } });
  await reopened.cancel();
  const pending = await drawer("Week ahead");
  expect(pending.words).toHaveValue(tuesday);
  await settleRead();
  expect(reads()).toEqual([friday]);
  expect(pending.dialog.queryByText("Every Friday at 4 pm")).not.toBeInTheDocument();
  expect(pending.dialog.getByRole("button", { name: "Create routine" })).toBeDisabled();
  await user.click(pending.dialog.getByRole("button", { name: "Read it again" }));
  await settleRead();
  expect(reads()).toEqual([friday, tuesday]);
  expect(pending.dialog.getByText("Every Tuesday at 2 pm")).toBeVisible();
  await pending.cancel();

  const other = await drawer("Replies I owe");
  expect(other.words).toHaveValue("Every weekday at 8 am, find the replies I owe");
  expect(other.dialog.getByText("Every weekday at 8 am")).toBeVisible();
  await settleRead();
  expect(reads()).toEqual([friday, tuesday]);
  expect(engine.paramsSent("routine.suggestion_add")).toEqual([]);
  expect(engine.paramsSent("routine.save")).toEqual([]);
});

const nearFuture = Date.parse("2031-06-01T16:00:00Z");

it.each([
  {
    unusable: "an elapsed one-off",
    first: {
      schedule_said: "Once at 4 pm",
      trigger: { kind: "once", at: nearFuture / 1000 },
    },
    hadPreview: "Once at 4 pm",
    couldSave: true,
  },
  {
    unusable: "a reading problem",
    first: {
      schedule_said: "Every Friday at 4 pm",
      trigger: { kind: "schedule", cron: "0 16 * * 5" },
      problem: "Slack isn't connected to Atlas yet.",
    },
    hadPreview: "Slack isn't connected to Atlas yet.",
    couldSave: false,
  },
] satisfies {
  unusable: string;
  first: Partial<RoutineReadResult>;
  hadPreview: string;
  couldSave: boolean;
}[])("keeps the words but does not restore $unusable", async ({ first, hadPreview, couldSave }) => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  vi.setSystemTime(nearFuture - 60_000);
  const engine = new FakeEngine();
  engine.work.suggestions = [
    {
      id: "week-ahead",
      area: "operations",
      name: "Week ahead",
      what: "lays out your coming week",
      cadence: "every Sunday at 6 pm",
      evidence: "You have meetings next week.",
      instruction: "Lay out my coming week",
      schedule: "0 18 * * 0",
    },
  ];
  engine.handlers["routine.read"] = (_params, { answer }) =>
    answer({
      name: "Week ahead",
      task: "Lay out my coming week",
      description: "Lays out your coming week.",
      ...(engine.paramsSent("routine.read").length === 1
        ? first
        : {
            schedule_said: "Every Monday at 9 am",
            trigger: { kind: "schedule", cron: "0 9 * * 1" },
          }),
    });
  const { user } = await openMainWindow({ engine });
  await railTo(user, "Routines");
  const open = async () => {
    const offer = within(await screen.findByRole("article", { name: "Week ahead" }));
    await user.click(offer.getByRole("button", { name: "Change it first" }));
    const dialog = within(await screen.findByRole("dialog", { name: "New routine" }));
    const words = await dialog.findByRole("textbox", { name: "What should Atlas do, and when?" });
    return { dialog, words, create: dialog.getByRole("button", { name: "Create routine" }) };
  };

  const words = "Lay out my coming week at 4 pm";
  const edited = await open();
  fireEvent.change(edited.words, { target: { value: words } });
  await act(() => vi.advanceTimersByTimeAsync(1_000));
  expect(edited.dialog.getByText(hadPreview)).toBeVisible();
  expect(edited.create).toHaveProperty("disabled", !couldSave);
  await user.click(edited.dialog.getByRole("button", { name: "Cancel" }));

  vi.setSystemTime(nearFuture);
  const reopened = await open();
  expect(reopened.words).toHaveValue(words);
  await act(() => vi.advanceTimersByTimeAsync(1_000));
  expect(engine.paramsSent("routine.read").map(({ sentence }) => sentence)).toEqual([words]);
  expect(reopened.dialog.queryByText(hadPreview)).not.toBeInTheDocument();
  expect(reopened.create).toBeDisabled();
  await user.click(reopened.dialog.getByRole("button", { name: "Read it again" }));
  await act(() => vi.advanceTimersByTimeAsync(1_000));
  expect(engine.paramsSent("routine.read").map(({ sentence }) => sentence)).toEqual([words, words]);
  expect(reopened.dialog.getByText("Every Monday at 9 am")).toBeVisible();
  expect(reopened.create).toBeEnabled();
});
