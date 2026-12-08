// Settings › Speech (speech.*): the local models first, English only then many languages, the
// chosen one marked; a download with its progress; Use from the next press; a cloud service set up
// with the user's key, which the engine tries before keeping, and a refused key said plainly.
import { screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { FakeEngine } from "./fake-engine";
import { GOOD_KEY } from "./fake-speech";
import { openMainWindow, railTo } from "./open-main-window";

async function openSpeech(engine = new FakeEngine()) {
  const page = await openMainWindow({ engine });
  await railTo(page.user, "Settings");
  await page.user.click(
    within(screen.getByRole("navigation", { name: "Settings" })).getByRole("button", {
      name: "Speech",
    }),
  );
  const section = within(await screen.findByRole("region", { name: "Speech" }));
  return { ...page, engine, section };
}

const names = (list: HTMLElement) =>
  within(list)
    .getAllByRole("listitem")
    .map((card) => card.getAttribute("aria-current") ?? "");

describe("Settings › Speech", () => {
  it("lists English-only models, then many-language ones, then cloud services, the chosen one marked", async () => {
    const { section } = await openSpeech();
    const english = await section.findByRole("list", { name: "English only" });
    const many = section.getByRole("list", { name: "Many languages" });
    expect(within(english).getByText("Parakeet v2")).toBeVisible();
    expect(within(english).getByRole("button", { name: "Download Parakeet v2" })).toBeVisible();
    expect(within(many).getByText("Parakeet v3")).toBeVisible();
    expect(names(many)).toEqual(["true"]);
    const cloud = section.getByRole("list", { name: "Cloud services" });
    expect(within(cloud).getByRole("button", { name: "Set up Deepgram" })).toBeVisible();
    expect(within(cloud).getByText(/Sent to Groq/)).toBeVisible();
  });

  it("names the selected missing model without replacing its download or size", async () => {
    const engine = new FakeEngine();
    engine.speech.chosen = "parakeet-tdt-0.6b-v2";
    const { section } = await openSpeech(engine);
    const row = within(
      await section.findByRole("listitem", { name: "Parakeet v2 Selected for speech" }),
    );
    expect(row.getByText("Selected for speech")).toBeVisible();
    expect(row.getByRole("button", { name: "Download Parakeet v2" })).toBeVisible();
    expect(row.getByText("700 MB")).toBeVisible();
    expect(section.getAllByText("Selected for speech")).toHaveLength(1);
    expect(section.queryByText("In use")).not.toBeInTheDocument();
  });

  it("leaves both local rows unmarked when a cloud model is selected", async () => {
    const engine = new FakeEngine();
    engine.speech.chosen = "deepgram-nova-3";
    const { section } = await openSpeech(engine);
    expect(await section.findByRole("button", { name: "Download Parakeet v2" })).toBeVisible();
    expect(section.getByRole("button", { name: "Use Parakeet v3" })).toBeVisible();
    expect(section.queryByText("Selected for speech")).not.toBeInTheDocument();
  });

  it("downloads a model with its progress, then listens with it from the next press", async () => {
    const { user, engine, section } = await openSpeech();
    await user.click(await section.findByRole("button", { name: "Download Parakeet v2" }));
    expect(
      await section.findByRole("progressbar", { name: "Downloading Parakeet v2" }),
    ).toBeVisible();

    engine.speech.received("parakeet-tdt-0.6b-v2", 350_000_000);
    await waitFor(() =>
      expect(section.getByRole("progressbar", { name: "Downloading Parakeet v2" })).toHaveAttribute(
        "aria-valuenow",
        "50",
      ),
    );

    engine.speech.received("parakeet-tdt-0.6b-v2", 700_000_000);
    await user.click(
      await section.findByRole("button", { name: "Use Parakeet v2" }, { timeout: 3000 }),
    );
    expect(
      await screen.findByText("Atlas listens with Parakeet v2 from your next press."),
    ).toBeVisible();
    expect(engine.speech.chosen).toBe("parakeet-tdt-0.6b-v2");
    expect(names(section.getByRole("list", { name: "English only" }))).toEqual(["true"]);
  });

  it("says plainly when the provider refuses a pasted key, and keeps one that works", async () => {
    const { user, engine, section } = await openSpeech();
    await user.click(await section.findByRole("button", { name: "Set up Groq" }));
    const sheet = within(await screen.findByRole("dialog", { name: "Groq key" }));
    expect(
      sheet.getByText("Atlas sends what you say to Groq, which bills your account."),
    ).toBeVisible();

    await user.type(sheet.getByLabelText("Groq key"), "two words refused");
    await user.click(sheet.getByRole("button", { name: "Save" }));
    expect(await sheet.findByRole("alert")).toHaveTextContent(
      "A key has no spaces or line breaks.",
    );

    await user.clear(sheet.getByLabelText("Groq key"));
    await user.type(sheet.getByLabelText("Groq key"), "a-key-groq-refuses");
    await user.click(sheet.getByRole("button", { name: "Save" }));
    expect(await sheet.findByRole("alert")).toHaveTextContent("Groq refused this key.");
    expect(
      engine.speech.cloud.find((each) => each.provider.id === "groq")?.provider.key_from,
    ).toBeNull();

    await user.clear(sheet.getByLabelText("Groq key"));
    await user.type(sheet.getByLabelText("Groq key"), GOOD_KEY);
    await user.click(sheet.getByRole("button", { name: "Save" }));
    expect(await screen.findByText("Your Groq key works.")).toBeVisible();
    await user.click(await section.findByRole("button", { name: "Use Groq" }));
    expect(await screen.findByText("Atlas listens with Groq from your next press.")).toBeVisible();
    expect(engine.speech.chosen).toBe("groq-whisper-large-v3-turbo");
  });
});
