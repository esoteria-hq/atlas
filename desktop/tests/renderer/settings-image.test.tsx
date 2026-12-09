// Settings › Models › Image: provider expand-to-connect with selectable & custom model IDs.
import { screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { FakeEngine } from "./fake-engine";
import { GOOD_KEY } from "./fake-image";
import { openMainWindow, railTo } from "./open-main-window";

async function openImage(engine = new FakeEngine()) {
  const page = await openMainWindow({ engine });
  await railTo(page.user, "Settings");
  await page.user.click(
    within(screen.getByRole("navigation", { name: "Settings" })).getByRole("button", {
      name: "Models",
    }),
  );
  const section = within(await screen.findByRole("region", { name: "Models" }));
  await page.user.click(section.getByRole("radio", { name: "Image" }));
  return { ...page, engine, section };
}

describe("Settings › Models › Image", () => {
  it("lists image providers and shows inactive until one is connected", async () => {
    const { section } = await openImage();
    expect(await section.findByText("Not configured")).toBeVisible();
    const list = section.getByRole("region", { name: "Providers" });
    expect(within(list).getByText("OpenAI")).toBeVisible();
    expect(within(list).getByText("Black Forest Labs")).toBeVisible();
  });

  it("refuses a bad key, then connects a provider with a custom model ID", async () => {
    const { user, engine, section } = await openImage();
    const list = await section.findByRole("region", { name: "Providers" });
    await user.click(within(list).getByRole("button", { name: /Black Forest Labs/ }));

    await user.type(within(list).getByLabelText("Black Forest Labs image key"), "bad-key");
    await user.click(within(list).getByRole("button", { name: "Connect" }));
    expect(await within(list).findByRole("alert")).toHaveTextContent(
      "Black Forest Labs refused this key. Check you copied all of it.",
    );

    await user.clear(within(list).getByLabelText("Black Forest Labs image key"));
    await user.type(within(list).getByLabelText("Black Forest Labs image key"), GOOD_KEY);
    await user.selectOptions(
      within(list).getByLabelText("Black Forest Labs image model"),
      "__custom__",
    );
    await user.type(
      within(list).getByLabelText("Black Forest Labs custom image model"),
      "flux-pro-1.1",
    );
    await user.click(within(list).getByRole("button", { name: "Connect" }));

    await waitFor(() => expect(engine.image.chosen).toBe("bfl:flux-pro-1.1"));
    expect(await section.findByText("Black Forest Labs · flux-pro-1.1")).toBeVisible();
  });

  it("switches active image provider with Set active", async () => {
    const engine = new FakeEngine();
    engine.image.keyed("openai", "environment");
    engine.image.keyed("xai", "key_file");
    engine.image.chosen = "openai-gpt-image-2";
    const { user, section } = await openImage(engine);
    const list = await section.findByRole("region", { name: "Providers" });

    await user.click(within(list).getByRole("button", { name: /xAI/ }));
    await user.click(within(list).getByRole("button", { name: "Set active" }));

    await waitFor(() => expect(engine.image.chosen).toBe("xai-grok-imagine-image-2.0"));
  });
});
