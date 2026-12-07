// Settings › Auto-review › Texts: two rows
// (docs/adr/2026-10-29-auto-review-checks-actions-under-a-code-floor.md).
import { act, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { FakeEngine } from "./fake-engine";
import { FakeSettings } from "./fake-settings";
import { openMainWindow, settingsTo } from "./open-main-window";

async function openTexts(engine: FakeEngine) {
  const page = await openMainWindow({ engine, sources: new FakeSettings().sources });
  await settingsTo(page.user, "Auto-review");
  return { ...page, texts: await screen.findByRole("region", { name: "Texts" }) };
}

const row = (texts: HTMLElement, name: string) =>
  within(texts)
    .getAllByRole("listitem")
    .find((item) => item.querySelector("b")?.textContent === name);

describe("Settings › Auto-review, texts", () => {
  it("is two rows: Text anyone without asking, then the people Atlas can text without asking", async () => {
    const { texts } = await openTexts(new FakeEngine());

    await within(texts).findByRole("switch", { name: "Text anyone without asking" });
    expect(row(texts, "Text anyone without asking")).toHaveTextContent(
      "Every text goes without a card.",
    );
    expect(row(texts, "People Atlas can text without asking")).toHaveTextContent(
      "Added when you press Always allow on a text.",
    );
  });

  it("Text anyone without asking is off until the user turns it on, and back off", async () => {
    const engine = new FakeEngine();
    const { user, texts } = await openTexts(engine);

    const anyone = await within(texts).findByRole("switch", {
      name: "Text anyone without asking",
    });
    expect(anyone).toHaveAttribute("aria-checked", "false");

    await user.click(anyone);
    await waitFor(() => expect(anyone).toHaveAttribute("aria-checked", "true"));
    expect(engine.textSends.withoutAsking).toBe(true);

    await user.click(anyone);
    await waitFor(() => expect(anyone).toHaveAttribute("aria-checked", "false"));
    expect(engine.textSends.withoutAsking).toBe(false);
  });

  it("lists the people Atlas can text by name, and Remove makes Atlas ask again", async () => {
    const engine = new FakeEngine();
    engine.textSends.allow("Sam Ortiz", "+15550000001");
    engine.textSends.allow("Priya Rao", "+15551234567");
    const { user, texts } = await openTexts(engine);

    const people = await within(texts).findByRole("list", {
      name: "People Atlas can text without asking",
    });
    expect(
      within(people)
        .getAllByRole("listitem")
        .map((item) => item.textContent),
    ).toEqual([expect.stringContaining("Priya Rao"), expect.stringContaining("Sam Ortiz")]);

    await user.click(within(people).getByRole("button", { name: "Remove Sam Ortiz" }));

    await waitFor(() => expect(within(texts).queryByText("Sam Ortiz")).toBeNull());
    expect(engine.textSends.removed).toEqual(["+15550000001"]);
  });

  it("takes one change at a time: a press while a change lands does nothing", async () => {
    const engine = new FakeEngine();
    engine.textSends.allow("Sam Ortiz", "+15550000001");
    const flip = engine.handlers["text_sends.without_asking"];
    let land = () => {};
    engine.handlers["text_sends.without_asking"] = (params, exchange) => {
      land = () => flip(params, exchange);
    };
    const { user, texts } = await openTexts(engine);
    const anyone = await within(texts).findByRole("switch", {
      name: "Text anyone without asking",
    });
    const remove = within(texts).getByRole("button", { name: "Remove Sam Ortiz" });
    const changes = () =>
      engine.requests.filter(
        (request) =>
          request.method.startsWith("text_sends.") && request.method !== "text_sends.read",
      ).length;

    await user.click(anyone);
    await waitFor(() => expect(changes()).toBe(1));
    await user.click(remove);
    await user.click(anyone);
    expect(changes()).toBe(1);

    act(() => land());
    await waitFor(() => expect(anyone).toHaveAttribute("aria-checked", "true"));
    await user.click(remove);
    await waitFor(() => expect(engine.textSends.removed).toEqual(["+15550000001"]));
  });

  it("says when there are none", async () => {
    const { texts } = await openTexts(new FakeEngine());

    expect(await within(texts).findByText("No one yet")).toBeVisible();
    expect(within(texts).queryByRole("list", { name: /People Atlas can text/ })).toBeNull();
  });
});
