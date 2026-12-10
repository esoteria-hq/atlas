// Settings › Models › Embeddings (self-hosted): local ONNX models, cloud OpenAI embeddings,
// safe fallback to the built-in static skill list when nothing is downloaded or configured, and
// hidden on hosted Atlas.
import { screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { ServerConnection } from "../../src/preload/bridge";
import { GOOD_EMBEDDING_KEY } from "./fake-embeddings";
import { FakeEngine } from "./fake-engine";
import { openMainWindow, railTo } from "./open-main-window";

const SELF_HOSTED: ServerConnection = {
  serverUrl: "https://atlas.example.com",
  token: "engine-token",
  selfHosted: true,
};

async function openEmbeddings(engine = new FakeEngine()) {
  const page = await openMainWindow({ engine, server: SELF_HOSTED });
  await railTo(page.user, "Settings");
  await page.user.click(
    within(screen.getByRole("navigation", { name: "Settings" })).getByRole("button", {
      name: "Models",
    }),
  );
  const section = within(await screen.findByRole("region", { name: "Models" }));
  await page.user.click(section.getByRole("radio", { name: "Embeddings" }));
  return { ...page, engine, section };
}

describe("Settings › Models › Embeddings", () => {
  it("hides Embeddings sub-tab on hosted Atlas", async () => {
    const page = await openMainWindow({ engine: new FakeEngine() });
    await railTo(page.user, "Settings");
    await page.user.click(
      within(screen.getByRole("navigation", { name: "Settings" })).getByRole("button", {
        name: "Models",
      }),
    );
    const section = within(await screen.findByRole("region", { name: "Models" }));
    expect(section.queryByRole("radio", { name: "Embeddings" })).toBeNull();
  });

  it("shows built-in static fallback initially with local and cloud choices below", async () => {
    const { section } = await openEmbeddings();
    expect(await section.findByText(/Built-in skill list/)).toBeVisible();

    const local = section.getByRole("region", { name: /On this computer/ });
    expect(within(local).getByText("BGE Base (recommended)")).toBeVisible();
    expect(within(local).getByText("BGE Small (lightweight)")).toBeVisible();
    expect(within(local).getAllByRole("button", { name: "Download" }).length).toBe(2);

    const cloud = section.getByRole("region", { name: "Cloud providers" });
    expect(within(cloud).getByText("OpenAI")).toBeVisible();
  });

  it("downloads the default local model with progress, activates it, and switches back off", async () => {
    const { user, engine, section } = await openEmbeddings();
    const local = await section.findByRole("region", { name: /On this computer/ });
    const [firstDownload] = within(local).getAllByRole("button", { name: "Download" });
    expect(firstDownload).toBeDefined();
    if (firstDownload) await user.click(firstDownload);

    engine.embeddings.received("bge-base-en-v1.5", 55_157_422);
    expect(await within(local).findByText("50%")).toBeVisible();

    engine.embeddings.received("bge-base-en-v1.5", 110_314_845);
    await waitFor(() => expect(within(local).getByText("Active")).toBeVisible(), { timeout: 3000 });

    await user.click(section.getByRole("button", { name: "Use built-in list" }));
    await waitFor(() => expect(engine.embeddings.chosen).toBe("off"));
  });

  it("refuses a bad OpenAI key and connects with a valid key", async () => {
    const { user, engine, section } = await openEmbeddings();
    const cloud = await section.findByRole("region", { name: "Cloud providers" });
    await user.click(within(cloud).getByRole("button", { name: /OpenAI/ }));

    await user.type(within(cloud).getByLabelText("OpenAI embeddings key"), "sk-bad-key");
    await user.click(within(cloud).getByRole("button", { name: "Connect" }));
    expect(await within(cloud).findByRole("alert")).toHaveTextContent("OpenAI refused that key.");

    await user.clear(within(cloud).getByLabelText("OpenAI embeddings key"));
    await user.type(within(cloud).getByLabelText("OpenAI embeddings key"), GOOD_EMBEDDING_KEY);
    await user.selectOptions(
      within(cloud).getByLabelText("OpenAI embeddings model"),
      "text-embedding-3-large",
    );
    await user.click(within(cloud).getByRole("button", { name: "Connect" }));
    await waitFor(() => expect(engine.embeddings.chosen).toBe("openai:text-embedding-3-large"));
  });
});
