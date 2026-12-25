// The cards that live in one place still wear the one card layout:
// the top line first, then the title, then the
// keys, decline first and the main key last with its book's dot. In a chat: the key card, Take
// over, the saved login's new-website ask, the receipt, an info card and the Mac app card; on
// Home: a result and a stuck card. The Connect card is a row by decision
// (docs/adr/2026-10-22-a-connect-card-is-a-row-under-the-answer.md), its keys in the same order,
// and so is a saved login's fill, with no keys (`saved-login.test.tsx`).
// The key card and the Connect row keep Not now in a chat: it is the Connect card's own answer,
// telling Atlas to carry on without the app.
import { screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { TaskView } from "../../src/contract/generated";

import { FakeEngine } from "./fake-engine";
import { openMainWindow, railTo, cardOf } from "./open-main-window";

const AT = new Date(2026, 10, 2, 14, 14).getTime() / 1000;

const job = (overrides: Partial<TaskView>): TaskView => ({
  steps: [],
  id: "job",
  session_id: "acme",
  instruction: "Build a list of sustainability heads",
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
  ...overrides,
});

describe("in a chat", () => {});

describe("on Home", () => {});

describe("on Needs you", () => {
  it("a chat's question stays in its chat, never on Needs you", async () => {
    const engine = new FakeEngine();
    engine.tasks.set("job", job({ wait_reason: "answer", updated_at: AT }));
    engine.seed(
      "acme",
      [
        ["rep", "Renew Acme"],
        ["atlas", "One thing first."],
      ],
      "Acme renewal",
    );
    engine.handlers["task.questions"] = (_params, { answer }) =>
      answer({
        question_id: "q-1",
        questions: [
          {
            question: "Which contract version should the renewal follow?",
            options: ["Current", "Previous"],
            answer_kind: "choice" as const,
            presentation: "question",
          },
        ],
      });
    const { user } = await openMainWindow({ engine });
    await railTo(user, /^Needs you/);

    expect(await screen.findByRole("heading", { level: 1, name: /Needs you/ })).toBeInTheDocument();
    expect(
      screen.queryByRole("region", {
        name: cardOf("Which contract version should the renewal follow?"),
      }),
    ).toBeNull();
  });
});
