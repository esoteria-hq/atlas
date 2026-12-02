// Settings → Auto-review says how Auto Review did over the last 30 days, in a line or two
// (`auto_review.numbers`): how many actions it checked and stopped, and of those stopped how many
// the user allowed anyway, turned down, or still has waiting.
import { screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { AutoReviewNumbersView } from "../../src/contract/generated";
import { FakeEngine } from "./fake-engine";
import { FakeSettings } from "./fake-settings";
import { openMainWindow, settingsTo } from "./open-main-window";

async function autoReview(numbers: Partial<AutoReviewNumbersView>) {
  const engine = new FakeEngine();
  engine.autoReviewNumbers.numbers = { ...engine.autoReviewNumbers.numbers, ...numbers };
  const page = await openMainWindow({ engine, sources: new FakeSettings().sources });
  await settingsTo(page.user, "Auto-review");
  return screen.findByRole("region", { name: "Auto-review" });
}

describe("Settings → Auto-review's numbers", () => {
  it("says what it checked and stopped, and what the user did with those stopped", async () => {
    const section = await autoReview({
      checked: 140,
      allowed: 128,
      stopped: 12,
      then_allowed: 9,
      then_denied: 2,
      waiting: 1,
    });

    expect(
      await within(section).findByText("Last 30 days: 140 actions checked, 12 stopped."),
    ).toBeInTheDocument();
    expect(
      within(section).getByText(
        "You allowed 9 of those anyway, turned down 2 and 1 waits for you.",
      ),
    ).toBeInTheDocument();
  });

  it("says only what it checked when it stopped nothing", async () => {
    const section = await autoReview({ checked: 1, allowed: 1 });

    expect(
      await within(section).findByText("Last 30 days: 1 action checked, none stopped."),
    ).toBeInTheDocument();
    expect(within(section).queryByText(/of those/)).toBeNull();
  });

  it("says nothing was checked yet for a new user", async () => {
    const section = await autoReview({});

    expect(
      await within(section).findByText("Last 30 days: nothing checked yet."),
    ).toBeInTheDocument();
  });
});
