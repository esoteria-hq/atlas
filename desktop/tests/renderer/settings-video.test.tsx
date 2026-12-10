// Settings › Models › Video: cloud providers (native + frames/speech) and local model server.
import { screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { FakeEngine } from "./fake-engine";
import { GOOD_VIDEO_KEY } from "./fake-video";
import { openMainWindow, railTo } from "./open-main-window";

async function openVideo(engine = new FakeEngine()) {
  const page = await openMainWindow({ engine });
  await railTo(page.user, "Settings");
  await page.user.click(
    within(screen.getByRole("navigation", { name: "Settings" })).getByRole("button", {
      name: "Models",
    }),
  );
  const section = within(await screen.findByRole("region", { name: "Models" }));
  await page.user.click(section.getByRole("radio", { name: "Video" }));
  return { ...page, engine, section };
}

describe("Settings › Models › Video", () => {
  it("lists cloud providers with mode chips and a local model server option", async () => {
    const { section } = await openVideo();
    expect(await section.findByText("Not configured")).toBeVisible();
    const cloud = section.getByRole("region", { name: /Cloud providers/ });
    expect(within(cloud).getByText("Google Gemini")).toBeVisible();
    expect(within(cloud).getByText("Native video")).toBeVisible();
    expect(within(cloud).getByText("Anthropic")).toBeVisible();
    const local = section.getByRole("region", { name: /On this computer/ });
    expect(within(local).getByText("Local server")).toBeVisible();
  });

  it("refuses a bad key, then connects a cloud composite provider with a custom model", async () => {
    const { user, engine, section } = await openVideo();
    const cloud = section.getByRole("region", { name: /Cloud providers/ });
    await user.click(within(cloud).getByRole("button", { name: /Anthropic/ }));

    await user.type(within(cloud).getByLabelText("Anthropic video key"), "bad-key-12345");
    await user.click(within(cloud).getByRole("button", { name: "Connect" }));
    expect(await within(cloud).findByRole("alert")).toHaveTextContent(
      "Anthropic refused this key. Check you copied all of it.",
    );

    await user.clear(within(cloud).getByLabelText("Anthropic video key"));
    await user.type(within(cloud).getByLabelText("Anthropic video key"), GOOD_VIDEO_KEY);
    await user.selectOptions(
      within(cloud).getByLabelText("Anthropic video model"),
      "claude-opus-5-5",
    );
    await user.click(within(cloud).getByRole("button", { name: "Connect" }));

    await waitFor(() => expect(engine.video.chosen).toBe("anthropic:claude-opus-5-5"));
    expect(await section.findByText("Anthropic · claude-opus-5-5")).toBeVisible();
  });

  it("connects a local model server for offline video watching", async () => {
    const { user, engine, section } = await openVideo();
    const local = section.getByRole("region", { name: /On this computer/ });
    await user.click(within(local).getByRole("button", { name: /Local server/ }));
    await user.click(within(local).getByRole("button", { name: "Connect" }));

    await waitFor(() => expect(engine.video.chosen).toBe("model-server:qwen2.5vl:7b"));
    expect(await section.findByText("Local server · qwen2.5vl:7b")).toBeVisible();
  });
});
