// Settings › Image (image.*): each provider Atlas can make pictures with on the user's key, its
// model named; with nobody set up, the page says pictures wait for one; a key tested before it is
// saved and a refused one said plainly; the first key that works makes the pictures, and Use
// moves them to another provider set up.
import { screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { FakeEngine } from "./fake-engine";
import { GOOD_KEY } from "./fake-image";
import { openMainWindow, railTo } from "./open-main-window";

async function openImage(engine = new FakeEngine()) {
  const page = await openMainWindow({ engine });
  await railTo(page.user, "Settings");
  await page.user.click(
    within(screen.getByRole("navigation", { name: "Settings" })).getByRole("button", {
      name: "Image",
    }),
  );
  const section = within(await screen.findByRole("region", { name: "Image" }));
  return { ...page, engine, section };
}

/** The names of the cards marked in use. */
const inUse = (list: HTMLElement) =>
  within(list)
    .getAllByRole("listitem", { current: true })
    .map((card) =>
      within(card)
        .getByRole("button", { name: /^Change / })
        .getAttribute("aria-label"),
    );

describe("Settings › Image", () => {
  it("lists each provider with its model, and says pictures wait until one is set up", async () => {
    const { section } = await openImage();
    const list = await section.findByRole("list", { name: "Image providers" });
    expect(within(list).getByText("Grok Imagine 2.0", { exact: false })).toBeVisible();
    expect(within(list).getByText(/Sent to Black Forest Labs/)).toBeVisible();
    expect(within(list).getByRole("button", { name: "Set up OpenAI" })).toBeVisible();
    expect(
      section.getByText("Nobody makes Atlas's pictures yet. Set up one of these to start."),
    ).toBeVisible();
  });

  it("tests a typed key, says plainly when it is refused, and the first that works makes the pictures", async () => {
    const { user, engine, section } = await openImage();
    await user.click(await section.findByRole("button", { name: "Set up Black Forest Labs" }));
    const sheet = within(await screen.findByRole("dialog", { name: "Black Forest Labs key" }));
    expect(
      sheet.getByText(
        "Atlas sends what you ask a picture of to Black Forest Labs, which bills your account." +
          " Needs prepaid credits on your Black Forest Labs account.",
      ),
    ).toBeVisible();

    await user.type(sheet.getByLabelText("Black Forest Labs key"), "a-key-bfl-refuses");
    await user.click(sheet.getByRole("button", { name: "Test" }));
    expect(await sheet.findByRole("alert")).toHaveTextContent(
      "Black Forest Labs refused this key. Check you copied all of it.",
    );
    expect(engine.image.tested).toEqual(["a-key-bfl-refuses"]);

    await user.clear(sheet.getByLabelText("Black Forest Labs key"));
    await user.type(sheet.getByLabelText("Black Forest Labs key"), GOOD_KEY);
    await user.click(sheet.getByRole("button", { name: "Save" }));
    expect(await screen.findByText("Your Black Forest Labs key works.")).toBeVisible();
    expect(engine.image.chosen).toBe("bfl-flux-3.1-image");
    const list = section.getByRole("list", { name: "Image providers" });
    expect(await within(list).findByText("In use")).toBeVisible();
    expect(
      section.queryByText("Nobody makes Atlas's pictures yet. Set up one of these to start."),
    ).toBeNull();
  });

  it("moves the pictures to another provider set up with Use", async () => {
    const engine = new FakeEngine();
    engine.image.keyed("openai", "environment");
    engine.image.keyed("xai", "key_file");
    engine.image.chosen = "openai-gpt-image-2";
    const { user, section } = await openImage(engine);

    await user.click(await section.findByRole("button", { name: "Use xAI" }));

    expect(await screen.findByText("Atlas makes pictures with xAI from now on.")).toBeVisible();
    expect(engine.image.chosen).toBe("xai-grok-imagine-image-2.0");
    expect(inUse(section.getByRole("list", { name: "Image providers" }))).toEqual(["Change xAI"]);
  });
});
