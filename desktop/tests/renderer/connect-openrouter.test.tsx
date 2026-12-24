// Connecting OpenRouter for pictures by signing in, from Make, a chat's Image model card and
// Settings › Image: what it costs is said before the user leaves, the window waits while they are
// on OpenRouter's page, and Atlas says what is left once they are back.
import { act, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { ModelSetupCard } from "../../src/contract/generated";
import { FakeEngine } from "./fake-engine";
import { APPROVAL_PAGE, NO_CREDIT_YET } from "./fake-image";
import { makeTask, openMake } from "./make-world";
import { openMainWindow, railTo } from "./open-main-window";
import { engineDoes, openSessionPage } from "./open-session";

/** Long enough for the window to ask Atlas again whether the browser came back. */
const comesBack = () => act(() => vi.advanceTimersByTimeAsync(3_100));

beforeEach(() => vi.useFakeTimers({ shouldAdvanceTime: true }));
afterEach(() => vi.useRealTimers());

async function makeAPicture(engine: FakeEngine) {
  const page = await openMake(engine);
  await page.user.click(screen.getByRole("button", { name: /What to make:/ }));
  await page.user.click(await screen.findByRole("menuitemradio", { name: "Picture" }));
  return page;
}

function drawing(): FakeEngine {
  const engine = new FakeEngine();
  engine.image.draws = true;
  return engine;
}

describe("connecting OpenRouter from Make", () => {
  it("says who is paid and how much before the user leaves, then waits for them", async () => {
    const engine = drawing();
    const { user, openSignIn } = await makeAPicture(engine);
    expect(screen.getByText(/OpenRouter is about 3¢ a picture/)).toBeVisible();

    await user.click(await screen.findByRole("button", { name: "Connect OpenRouter" }));

    const asks = within(screen.getByRole("dialog", { name: "Connect OpenRouter" }));
    expect(asks.getByText(/\$5\.80 by card, before tax, buys \$5/)).toBeVisible();
    expect(openSignIn).not.toHaveBeenCalled();

    await user.click(asks.getByRole("button", { name: "Continue to OpenRouter" }));

    const waits = within(await screen.findByRole("dialog", { name: "Waiting for OpenRouter" }));
    expect(openSignIn).toHaveBeenCalledExactlyOnceWith(APPROVAL_PAGE);
    expect(waits.getByText(/shows Atlas as localhost:8700/)).toBeVisible();

    engine.image.approved();
    await comesBack();

    const done = within(await screen.findByRole("dialog", { name: "OpenRouter is connected" }));
    expect(done.getByText("Nano Banana 2.1 makes your pictures now.")).toBeVisible();
    await user.click(done.getByRole("button", { name: "Done" }));
    expect(screen.queryByText(/Atlas draws pictures itself/)).toBeNull();
  });

  it("asks for credit where the account has none, and under the box until there is some", async () => {
    const engine = drawing();
    const { user, computer } = await makeAPicture(engine);
    await user.click(await screen.findByRole("button", { name: "Connect OpenRouter" }));
    await user.click(screen.getByRole("button", { name: "Continue to OpenRouter" }));
    await screen.findByRole("dialog", { name: "Waiting for OpenRouter" });

    engine.image.approved(NO_CREDIT_YET);
    await comesBack();

    const left = within(await screen.findByRole("dialog", { name: "OpenRouter is connected" }));
    expect(left.getByText(NO_CREDIT_YET.said)).toBeVisible();
    await user.click(left.getByRole("button", { name: "Add credit" }));
    expect(computer.linksOpened).toEqual([NO_CREDIT_YET.at]);
    await user.click(left.getByRole("button", { name: "Later" }));
    expect(screen.getByText(new RegExp(NO_CREDIT_YET.said))).toBeVisible();

    engine.image.credit = null;
    await act(() => vi.advanceTimersByTimeAsync(10_100));

    await waitFor(() => expect(screen.queryByText(new RegExp(NO_CREDIT_YET.said))).toBeNull());
  });

  it.each(["its turn ends", "it lands"])(
    "says a picture was drawn for want of credit once %s",
    async (when) => {
      const engine = drawing();
      engine.image.approved();
      const { user } = await makeAPicture(engine);
      await user.type(screen.getByRole("textbox", { name: "Say what to make" }), "A fox{Enter}");
      const run = await engine.nextRun();
      const said = "OpenRouter was out of credit for your last picture, so Atlas drew it itself.";
      engine.image.credit = { ...NO_CREDIT_YET, said, watch: false };

      if (when === "its turn ends") makeTask(engine, run.sessionId, "completed");
      await act(() => vi.advanceTimersByTimeAsync(when === "its turn ends" ? 1_100 : 3_100));

      expect(await screen.findByText(new RegExp(said), undefined, { timeout: 500 })).toBeVisible();
      expect(screen.getByRole("button", { name: "Add credit" })).toBeVisible();
    },
  );

  it("says why when the user says no, and asks again from there", async () => {
    const engine = drawing();
    const { user } = await makeAPicture(engine);
    await user.click(await screen.findByRole("button", { name: "Connect OpenRouter" }));
    await user.click(screen.getByRole("button", { name: "Continue to OpenRouter" }));
    await screen.findByRole("dialog", { name: "Waiting for OpenRouter" });

    engine.image.declined();
    await comesBack();

    const again = within(await screen.findByRole("dialog", { name: "Connect OpenRouter" }));
    expect(again.getByRole("alert")).toHaveTextContent("you said no on OpenRouter's page");
    expect(again.getByRole("button", { name: "Continue to OpenRouter" })).toBeEnabled();
  });

  it("keeps waiting when its window is closed, until the user stops it", async () => {
    const engine = drawing();
    const { user } = await makeAPicture(engine);
    await user.click(await screen.findByRole("button", { name: "Connect OpenRouter" }));
    await user.click(screen.getByRole("button", { name: "Continue to OpenRouter" }));
    const waits = await screen.findByRole("dialog", { name: "Waiting for OpenRouter" });

    await user.click(within(waits).getByRole("button", { name: "Close" }));
    await user.click(screen.getByRole("button", { name: "Waiting for OpenRouter" }));
    await user.click(screen.getByRole("button", { name: "Stop waiting" }));

    expect(await screen.findByRole("button", { name: "Connect OpenRouter" })).toBeVisible();
    expect(engine.paramsSent("image.cancel_sign_in")).toHaveLength(1);
  });

  it("asks nobody to pay whose ChatGPT plan makes their pictures", async () => {
    const engine = drawing();
    engine.image.onPlan = true;
    await makeAPicture(engine);

    expect(await screen.findByText(/Your ChatGPT plan makes the pictures/)).toBeVisible();
    expect(screen.queryByRole("button", { name: "Connect OpenRouter" })).toBeNull();
  });

  it("offers a key already here before a sign-in", async () => {
    const engine = drawing();
    engine.image.keyed("openrouter", "key_file");
    await makeAPicture(engine);

    expect(await screen.findByRole("button", { name: "Enable OpenRouter" })).toBeVisible();
    expect(screen.queryByRole("button", { name: "Connect OpenRouter" })).toBeNull();
  });
});

const CARD: Omit<ModelSetupCard, "session_id"> = {
  id: "model-card-1",
  tool_call_id: "call-img-1",
  capability: "image",
  name: "Image model",
  why: "to generate your picture",
  state: "waiting",
  asked_at: 1000,
  configured_label: "",
  reusable_provider: null,
  providers: [
    {
      id: "openai",
      name: "OpenAI",
      model: "gpt-image-2",
      keys_at: "https://platform.openai.com/api-keys",
      key_from: null,
    },
  ],
};

it("connects from a chat's Image model card, where pasting a key still works", async () => {
  const engine = new FakeEngine();
  const { user, messageBox } = await openSessionPage(engine);
  await user.type(messageBox(), "Make me a poster{Enter}");
  const run = await engine.nextRun();
  await engineDoes(() => {
    run.toolStart("call-img-1", "GenerateImage", { description: "poster" });
    run.toolComplete("call-img-1", "GenerateImage", true, "Setup card shown.");
    engine.modelSetupCards.ask({ ...CARD, session_id: run.sessionId });
    run.complete("That needs an image model.");
  });
  const card = within(await screen.findByRole("region", { name: "Image model" }));

  await user.click(await card.findByRole("button", { name: "Paste a key" }));
  expect(card.getByLabelText("OpenAI API key")).toBeVisible();
  await user.click(card.getByRole("button", { name: "Connect OpenRouter" }));
  await user.click(screen.getByRole("button", { name: "Continue to OpenRouter" }));

  expect(await screen.findByRole("dialog", { name: "Waiting for OpenRouter" })).toBeVisible();

  // The card says it from here, and the chat carries on under it.
  engine.image.approved();
  await engineDoes(() =>
    engine.modelSetupCards.settled("model-card-1", "OpenRouter · google/gemini-nano-banana-2.1"),
  );
  expect(await screen.findByRole("region", { name: "Image model ready" })).toBeVisible();
  expect(screen.queryByRole("dialog")).toBeNull();
});

it.each([
  ["image", "Connect OpenRouter", false],
  ["audio", "Set up", true],
] as const)(
  "says all of why the %s card is there beside its keys",
  async (capability, key, cut) => {
    const engine = new FakeEngine();
    const { user, messageBox } = await openSessionPage(engine);
    await user.type(messageBox(), "Make me a poster{Enter}");
    const run = await engine.nextRun();
    const why = "to make the hero photograph for your spring dinner invitation";
    await engineDoes(() => {
      run.toolStart("call-img-1", "GenerateImage", { description: "poster" });
      run.toolComplete("call-img-1", "GenerateImage", true, "Setup card shown.");
      engine.modelSetupCards.ask({ ...CARD, capability, why, session_id: run.sessionId });
      run.complete("That needs a model.");
    });

    await screen.findByRole("button", { name: key });

    // With one key beside it the line stays one line, its words in full on hover.
    expect(screen.getByText(why).classList.contains("truncate")).toBe(cut);
  },
);

it("signs in from OpenRouter's row in Settings › Image, beside its key field", async () => {
  const engine = new FakeEngine();
  const { user, openSignIn } = await openMainWindow({ engine });
  await railTo(user, "Settings");
  await user.click(
    within(screen.getByRole("navigation", { name: "Settings" })).getByRole("button", {
      name: "Models",
    }),
  );
  const section = within(await screen.findByRole("region", { name: "Models" }));
  await user.click(section.getByRole("radio", { name: "Image" }));
  const list = within(await section.findByRole("region", { name: "Providers" }));

  await user.click(list.getByRole("button", { name: /OpenRouter/ }));
  expect(list.getByLabelText("OpenRouter image key")).toBeVisible();
  await user.click(list.getByRole("button", { name: "Connect OpenRouter" }));
  await user.click(screen.getByRole("button", { name: "Continue to OpenRouter" }));

  await waitFor(() => expect(openSignIn).toHaveBeenCalledWith(APPROVAL_PAGE));
  engine.image.approved();
  await comesBack();
  await user.click(await screen.findByRole("button", { name: "Done" }));
  expect(await section.findByText("OpenRouter · Nano Banana 2.1")).toBeVisible();
});
