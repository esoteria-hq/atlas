// Only the Atlas cards on screen in the focused window acknowledge their work's notices; a line
// doesn't.
import { act, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { CLAIM_EVERY_MS } from "../../src/renderer/app/task-notifications";
import { eventually } from "./eventually";
import { FakeEngine } from "./fake-engine";
import { atlasWork } from "./fake-atlas-work";
import { PRICING_DRAFT, reviewingCard } from "./fake-execution-reviews";
import { openMainWindow, railTo, rowOf } from "./open-main-window";

it.each(["Home", "Approvals", "Unfocused Home"])(
  "reports the work whose cards show on %s when claiming notifications",
  async (surface) => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    vi.spyOn(document, "hasFocus").mockReturnValue(surface !== "Unfocused Home");
    const engine = new FakeEngine();
    reviewingCard(engine);
    atlasWork(
      engine,
      "other-pricing",
      { title: "Other pricing work", needs_you: true },
      { status: "waiting", wait_reason: "answer" },
    );
    engine.handlers["task.questions"] = (_params, { answer }) =>
      answer({
        question_id: "q",
        questions: [
          {
            question: "Which price list?",
            options: ["2026"],
            answer_kind: "choice" as const,
            presentation: "question",
          },
        ],
      });
    atlasWork(engine, "older-result", {
      title: "Older result",
      communication: "Something to know.",
      scheduled_at: 1700000000,
    });
    const { user } = await openMainWindow({ engine });
    const claims = async (viewing: string[]) => {
      const before = engine.requests.length;
      await act(() => vi.advanceTimersByTimeAsync(CLAIM_EVERY_MS));
      await eventually(() => {
        const claim = engine.requests
          .slice(before)
          .filter((request) => request.method === "notification.claim")
          .at(-1);
        expect(claim).toBeDefined();
        const ids = (claim?.params as { viewing_execution_ids?: string[] } | undefined)
          ?.viewing_execution_ids;
        expect(ids?.slice().sort()).toEqual(viewing);
      });
    };
    if (surface === "Approvals") {
      await railTo(user, /^Needs you/);
      const other = await screen.findByRole("button", { name: rowOf(PRICING_DRAFT.summary) });
      expect(other).toBeVisible();
    } else {
      // Home's leaf is a line until it is pressed.
      const leaf = await screen.findByRole("button", { name: rowOf("Which price list?") });
      await claims([]);
      await user.click(leaf);
    }
    expect(await screen.findByRole("region", { name: "Which price list?" })).toBeVisible();
    await claims(surface === "Unfocused Home" ? [] : ["other-pricing"]);
  },
);

it("batches all claimed notification IDs into one notification.ack RPC", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  const engine = new FakeEngine();
  let claimed = false;
  engine.handlers["notification.claim"] = (_params, { answer }) => {
    if (claimed) return answer({ notifications: [] });
    claimed = true;
    answer({
      notifications: [
        {
          id: "n-1",
          task_id: "t-1",
          kind: "approval",
          heading: "First",
          session_id: "s1",
          card_id: "c1",
          created_at: 1,
        },
        {
          id: "n-2",
          task_id: "t-2",
          kind: "question",
          heading: "Second",
          session_id: "s2",
          card_id: null,
          created_at: 2,
        },
        {
          id: "n-3",
          task_id: "t-3",
          kind: "message",
          heading: "Third",
          session_id: "s3",
          card_id: null,
          created_at: 3,
        },
      ],
    });
  };
  await openMainWindow({ engine });
  await act(() => vi.advanceTimersByTimeAsync(CLAIM_EVERY_MS));
  await eventually(() => {
    const acks = engine.requests.filter((request) => request.method === "notification.ack");
    expect(acks).toHaveLength(1);
    expect((acks[0]?.params as { ids?: string[] } | undefined)?.ids).toEqual(["n-1", "n-2", "n-3"]);
  });
});
