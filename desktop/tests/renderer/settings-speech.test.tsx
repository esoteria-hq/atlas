// Settings › Models › Speech: unified local models card, downloads, and cloud providers with
// selectable/custom models.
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
      name: "Models",
    }),
  );
  const section = within(await screen.findByRole("region", { name: "Models" }));
  await page.user.click(section.getByRole("radio", { name: "Audio" }));
  return { ...page, engine, section };
}

describe("Settings › Models › Speech", () => {
  it("lists on-device models in one card and cloud providers below", async () => {
    const { section } = await openSpeech();
    const local = await section.findByRole("region", { name: /On this computer/ });
    expect(within(local).getByText("Parakeet v2")).toBeVisible();
    expect(within(local).getByText("Parakeet v3")).toBeVisible();
    expect(within(local).getByRole("button", { name: "Download" })).toBeVisible();

    const cloud = section.getByRole("region", { name: "Cloud providers" });
    expect(within(cloud).getByText("Deepgram")).toBeVisible();
    expect(within(cloud).getByText("Groq")).toBeVisible();

    const audioUnderstanding = await section.findByRole("region", { name: /Audio understanding/ });
    expect(within(audioUnderstanding).getByText("Google Gemini")).toBeVisible();
    expect(within(audioUnderstanding).getByText("Local server")).toBeVisible();
  });

  it("downloads a local model with progress and switches to it", async () => {
    const { user, engine, section } = await openSpeech();
    const local = await section.findByRole("region", { name: /On this computer/ });
    await user.click(within(local).getByRole("button", { name: "Download" }));

    engine.speech.received("parakeet-tdt-0.6b-v2", 350_000_000);
    expect(await within(local).findByText("50%")).toBeVisible();

    engine.speech.received("parakeet-tdt-0.6b-v2", 700_000_000);
    await user.click(
      await within(local).findByRole("button", { name: "Select" }, { timeout: 3000 }),
    );
    await waitFor(() => expect(engine.speech.chosen).toBe("parakeet-tdt-0.6b-v2"));
  });

  it("refuses a bad cloud key and connects with a custom model ID", async () => {
    const { user, engine, section } = await openSpeech();
    const cloud = await section.findByRole("region", { name: "Cloud providers" });
    await user.click(within(cloud).getByRole("button", { name: /Groq/ }));

    await user.type(within(cloud).getByLabelText("Groq speech key"), "a-key-groq-refuses");
    await user.click(within(cloud).getByRole("button", { name: "Connect" }));
    expect(await within(cloud).findByRole("alert")).toHaveTextContent("Groq refused this key.");

    await user.clear(within(cloud).getByLabelText("Groq speech key"));
    await user.type(within(cloud).getByLabelText("Groq speech key"), GOOD_KEY);
    await user.selectOptions(within(cloud).getByLabelText("Groq speech model"), "__custom__");
    await user.type(within(cloud).getByLabelText("Groq custom speech model"), "whisper-large-v3");
    await user.click(within(cloud).getByRole("button", { name: "Connect" }));
    await waitFor(() => expect(engine.speech.chosen).toBe("groq:whisper-large-v3"));
  });

  it("saves speech language and local voice memo voice preferences", async () => {
    const { user, engine, section } = await openSpeech();
    const prefs = await section.findByRole("region", { name: "Voice and language" });

    const language = within(prefs).getByLabelText("Speech language");
    expect(language).toHaveValue("en");
    expect(within(prefs).getByText(/local multilingual and cloud speech/i)).toBeVisible();
    await user.selectOptions(language, "es");
    await waitFor(() => expect(engine.speech.language).toBe("es"));
    expect(language).toHaveValue("es");

    const voice = within(prefs).getByLabelText("Voice memo voice");
    expect(voice).toHaveValue("af_heart");
    await user.selectOptions(voice, "bf_emma");
    await waitFor(() => expect(engine.speech.voice).toBe("bf_emma"));
    expect(voice).toHaveValue("bf_emma");
  });

  it("downloads local Kokoro TTS and connects a local TTS server", async () => {
    const { user, engine, section } = await openSpeech();
    const tts = await section.findByRole("region", { name: /Voice memos/ });
    expect(within(tts).getByText("Kokoro 82M")).toBeVisible();
    expect(within(tts).getByText("Local TTS server")).toBeVisible();
    expect(within(tts).getByText("Deepgram Aura-2")).toBeVisible();

    await user.click(within(tts).getByRole("button", { name: "Download" }));
    engine.speech.received("kokoro-82m-onnx", 66_589_052);
    expect(await within(tts).findByText("50%")).toBeVisible();
    engine.speech.received("kokoro-82m-onnx", 133_178_105);
    expect(await within(tts).findByRole("button", { name: "Delete" })).toBeVisible();

    await user.click(within(tts).getByRole("button", { name: /Local TTS server/ }));
    await user.selectOptions(within(tts).getByLabelText("Local TTS model"), "qwen3-tts");
    const voiceInput = within(tts).getByLabelText("Local TTS voice");
    await user.clear(voiceInput);
    await user.type(voiceInput, "narrator");
    await user.click(within(tts).getByRole("button", { name: "Connect" }));

    await waitFor(() => expect(engine.speech.ttsChosen).toBe("tts-server"));
    expect(engine.speech.ttsServer.model).toBe("qwen3-tts");
    expect(engine.speech.ttsServer.voice).toBe("narrator");

    await user.click(within(tts).getByRole("button", { name: "Use local" }));
    await waitFor(() => expect(engine.speech.ttsChosen).toBe("kokoro-82m-onnx"));
  });
});
