// Only the Atlas cards on screen in the focused window acknowledge their work's durable notices: a
// result or a waiting draft shown only as a line (Home, Needs you) doesn't.
import { screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { eventually } from "./eventually";
import { FakeEngine } from "./fake-engine";
import { atlasWork } from "./fake-atlas-work";
import { PRICING_DRAFT, reviewingCard } from "./fake-execution-reviews";
import { openMainWindow, railTo, rowOf } from "./open-main-window";

it.each(["Home", "Approvals", "Unfocused Home"])(
  "reports the work whose cards show on %s when claiming notifications",
  async (surface) => {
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
    if (surface === "Approvals") await railTo(user, /^Needs you/);
    expect(await screen.findByRole("region", { name: "Which price list?" })).toBeVisible();
    // The question holds Atlas up, so it is open; the draft waits as a line, and on Home its work's
    // result is a line in Atlas says too (C2): a line acknowledges nothing.
    expect(await screen.findByRole("button", { name: rowOf(PRICING_DRAFT.summary) })).toBeVisible();
    await eventually(
      () => {
        const claim = [...engine.requests]
          .reverse()
          .find((request) => request.method === "notification.claim");
        expect(claim).toBeDefined();
        const ids = (claim?.params as { viewing_execution_ids?: string[] } | undefined)
          ?.viewing_execution_ids;
        expect(ids?.slice().sort()).toEqual(surface === "Unfocused Home" ? [] : ["other-pricing"]);
      },
      // The window claims a second after it opens, then every five seconds.
      { timeout: 6000 },
    );
  },
);
