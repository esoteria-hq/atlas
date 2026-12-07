// Settings › Language (model_key.get, .save, .test, .remove, .use_subscription,
// .leave_subscription, .programs): whose AI Atlas thinks with, on the shared provider cards; the
// user's Claude and ChatGPT plans first, each named by the account its program is signed in to,
// checked signed in before Atlas runs on them, what's missing said plainly under the card, Use a
// different account signing the program in to another for Atlas alone (on this computer only), a
// token from `claude setup-token` taken on a server and never shown again; then each provider the user brings a key to, its sheet taking the model and the key,
// checked with the provider, refused keys said in its words and nothing kept, Test for a key typed
// or saved; then the user's own model server by its address, a key only if it asks for one, what
// Atlas can't do on the model said in Runs on. The model choice is
// settings-language-choice.test.tsx's.
import { act, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { FakeEngine } from "./fake-engine";
import { FakeSelfHosting } from "./fake-self-hosting";
import {
  CLAUDE_KEY,
  card,
  ELSEWHERE,
  offered,
  openLanguage,
  pasteKey,
  saves,
  sheetOf,
  typeModel,
  uses,
} from "./settings-language-page";

const DEEPSEEK_KEY = "sk-deepseek-the-users-own-key";
const GEMINI_KEY = "AIzaSy-the-users-own-gemini-key";
const GEMINI_FREE =
  "Free up to Google's limits on calls a minute and a day. On the free tier, Google may use what Atlas sends to improve its products.";
const SETUP_TOKEN = "sk-ant-oat01-the-users-own-setup-token";
const KEYED = ["OpenAI", "Anthropic", "OpenRouter", "DeepSeek", "Kimi", "Gemini"];
const NO_PICTURES =
  "qwen3:4b can't take pictures, so Atlas can't look at web pages or pictures you send it.";

const names = (list: HTMLElement) =>
  within(list)
    .getAllByRole("listitem")
    .map((each) => each.querySelector("b")?.textContent);

describe("Settings › Language", () => {
  it("on Atlas's plan, runs on Atlas's AI until a key is saved", async () => {
    const engine = new FakeEngine();
    engine.modelKey.onPlan("atlas-key");
    const { section } = await openLanguage(engine);

    expect(await section.findByText("Atlas's AI")).toBeInTheDocument();
    expect(section.getByText("Included in your plan.")).toBeInTheDocument();
  });

  it("with no gateway, runs on the key in Atlas's key file, which no plan includes", async () => {
    const { section } = await openLanguage();

    expect(await section.findByText("Atlas's AI")).toBeInTheDocument();
    expect(section.getByText("On the AI key this Atlas was set up with.")).toBeInTheDocument();
    expect(section.queryByText("Included in your plan.")).toBeNull();
  });

  it("with no gateway and no key anywhere, says to add a key or choose a subscription", async () => {
    const engine = new FakeEngine();
    engine.modelKey.noKeyFile();
    const { section } = await openLanguage(engine);

    expect(await section.findByText("No key yet")).toBeInTheDocument();
    expect(
      section.getByText(
        "Add an AI key below, or choose your Claude or ChatGPT subscription. Atlas waits until then.",
      ),
    ).toBeInTheDocument();
  });

  it("lists the plans first, then each provider with a key, then the user's own model, each saying whose it is and where it goes", async () => {
    const { section } = await openLanguage();

    const plans = await section.findByRole("list", { name: "Your plan" });
    expect(names(plans)).toEqual(["Claude", "ChatGPT"]);
    expect(within(plans).getAllByText("Your plan", { selector: "span" })).toHaveLength(2);
    expect(card(section, "Claude").getByText(/Sent to Anthropic/)).toBeVisible();
    const keyed = section.getByRole("list", { name: "Your key" });
    expect(names(keyed)).toEqual(KEYED);
    for (const name of KEYED) {
      expect(card(section, name).getByText("Your key")).toBeVisible();
      expect(card(section, name).getByText(new RegExp(`Sent to ${name}`))).toBeVisible();
      expect(card(section, name).getByRole("button", { name: `Set up ${name}` })).toBeEnabled();
    }
    const own = section.getByRole("list", { name: "My own model" });
    expect(names(own)).toEqual(["My own model"]);
    expect(card(section, "My own model").getByText("Free")).toBeVisible();
    expect(card(section, "My own model").getByText(/On this computer/)).toBeVisible();
    const order = [...document.querySelectorAll("ul[aria-label]")].map((list) =>
      list.getAttribute("aria-label"),
    );
    expect(order.filter((label) => label !== "Settings")).toEqual(
      expect.arrayContaining(["Your plan", "Your key", "My own model"]),
    );
    expect(order.indexOf("Your plan")).toBeLessThan(order.indexOf("Your key"));
    expect(order.indexOf("Your key")).toBeLessThan(order.indexOf("My own model"));
  });

  it("saves the user's own key for the provider and model they choose", async () => {
    const engine = new FakeEngine();
    engine.modelKey.takes.add(CLAUDE_KEY);
    const { user, section } = await openLanguage(engine);
    const sheet = await sheetOf(user, section, "Anthropic");

    expect(sheet.getByRole("combobox", { name: "Model" })).toHaveValue("claude-sonnet-5-5");
    await pasteKey(user, sheet, "Anthropic key", CLAUDE_KEY);
    await user.click(sheet.getByRole("button", { name: "Save" }));

    expect(await section.findByText("Your own key")).toBeInTheDocument();
    expect(section.getByText(/Anthropic · claude-sonnet-5-5/)).toBeInTheDocument();
    expect(card(section, "Anthropic").getByText("In use")).toBeVisible();
    expect(await screen.findByText("Atlas now runs on your Anthropic key.")).toBeInTheDocument();
    expect(screen.queryByRole("dialog", { name: "Anthropic key" })).toBeNull();
    expect(engine.modelKey.saved).toBe(CLAUDE_KEY);
    expect(document.body.textContent).not.toContain(CLAUDE_KEY);
  });

  it("offers DeepSeek and Kimi, each with its models and where to make a key", async () => {
    const { user, section } = await openLanguage();

    const deepseek = await sheetOf(user, section, "DeepSeek");
    expect(deepseek.getByRole("combobox", { name: "Model" })).toHaveValue("deepseek-flash");
    expect(offered(deepseek)).toEqual([
      "deepseek-flash (recommended)",
      "deepseek-v4-pro",
      "Another model…",
    ]);
    expect(deepseek.getByRole("link", { name: "platform.deepseek.com" })).toHaveAttribute(
      "href",
      "https://platform.deepseek.com/api_keys",
    );
    await user.click(deepseek.getByRole("button", { name: "Close" }));

    const kimi = await sheetOf(user, section, "Kimi");
    expect(offered(kimi)).toEqual([
      "kimi-k3.1-pro (recommended)",
      "kimi-k3.1-pro-highspeed",
      "kimi-k3",
      "Another model…",
    ]);
    expect(kimi.getByRole("link", { name: "platform.kimi.ai" })).toHaveAttribute(
      "href",
      "https://platform.kimi.ai/console/api-keys",
    );
    expect(kimi.queryByText(new RegExp(GEMINI_FREE.slice(0, 20)))).toBeNull();
  });

  it("offers Gemini's free models first, where to make a key, and what its free tier asks", async () => {
    const { user, section } = await openLanguage();
    const sheet = await sheetOf(user, section, "Gemini");

    expect(sheet.getByRole("combobox", { name: "Model" })).toHaveValue("gemini-3.5-flash-lite");
    expect(offered(sheet)).toEqual([
      "gemini-3.5-flash-lite (recommended)",
      "gemini-3.8-flash",
      "gemini-4-hydrogen",
      "Another model…",
    ]);
    expect(sheet.getByRole("link", { name: "aistudio.google.com" })).toBeVisible();
    expect(sheet.getByText(new RegExp(GEMINI_FREE.slice(0, 40)))).toBeVisible();
  });

  it("saves the user's own Gemini key, and says plainly when Google refuses one", async () => {
    const engine = new FakeEngine();
    engine.modelKey.takes.add(GEMINI_KEY);
    const { user, section } = await openLanguage(engine);
    const sheet = await sheetOf(user, section, "Gemini");

    await pasteKey(user, sheet, "Gemini key", "AIza-a-deleted-gemini-key");
    await user.click(sheet.getByRole("button", { name: "Save" }));
    expect(await sheet.findByRole("alert")).toHaveTextContent("Gemini refused that key.");
    expect(engine.modelKey.saved).toBeNull();

    await user.clear(sheet.getByLabelText("Gemini key"));
    await pasteKey(user, sheet, "Gemini key", GEMINI_KEY);
    await user.click(sheet.getByRole("button", { name: "Save" }));
    expect(await section.findByText(/Gemini · gemini-3.5-flash-lite/)).toBeInTheDocument();
    expect(engine.modelKey.saved).toBe(GEMINI_KEY);
    expect(document.body.textContent).not.toContain(GEMINI_KEY);
  });

  it("changes only the model on the saved key, without the key pasted again", async () => {
    const engine = new FakeEngine();
    engine.modelKey.takes.add(GEMINI_KEY);
    const { user, section } = await openLanguage(engine);
    const first = await sheetOf(user, section, "Gemini");
    await pasteKey(user, first, "Gemini key", GEMINI_KEY);
    await user.click(first.getByRole("button", { name: "Save" }));
    expect(await section.findByText(/Gemini · gemini-3.5-flash-lite/)).toBeInTheDocument();

    const sheet = await sheetOf(user, section, "Gemini", { key: "Change" });
    expect(sheet.getByRole("combobox", { name: "Model" })).toHaveValue("gemini-3.5-flash-lite");
    await user.selectOptions(sheet.getByRole("combobox", { name: "Model" }), "gemini-3.8-flash");
    expect(sheet.getByLabelText("Gemini key")).toHaveValue("");
    expect(sheet.getByLabelText("Gemini key")).toHaveAttribute(
      "placeholder",
      "Leave empty to keep your saved key",
    );
    await user.click(sheet.getByRole("button", { name: "Save" }));

    expect(await section.findByText(/Gemini · gemini-3.8-flash/)).toBeInTheDocument();
    expect(saves(engine).at(-1)).toEqual({
      provider: "gemini",
      model: "gemini-3.8-flash",
      key: null,
    });
    expect(engine.modelKey.saved).toBe(GEMINI_KEY);
  });

  it("asks another provider for its own key", async () => {
    const engine = new FakeEngine();
    engine.modelKey.takes.add(GEMINI_KEY);
    const { user, section } = await openLanguage(engine);
    const gemini = await sheetOf(user, section, "Gemini");
    await pasteKey(user, gemini, "Gemini key", GEMINI_KEY);
    await user.click(gemini.getByRole("button", { name: "Save" }));
    expect(await section.findByText(/Gemini · gemini-3.5-flash-lite/)).toBeInTheDocument();

    const anthropic = await sheetOf(user, section, "Anthropic");

    expect(anthropic.getByLabelText("Anthropic key")).toHaveAttribute("placeholder", "");
    expect(anthropic.getByRole("button", { name: "Save" })).toBeDisabled();
  });

  it("saves the user's own DeepSeek key, and says plainly when DeepSeek refuses one", async () => {
    const engine = new FakeEngine();
    engine.modelKey.takes.add(DEEPSEEK_KEY);
    const { user, section } = await openLanguage(engine);
    const sheet = await sheetOf(user, section, "DeepSeek");

    await pasteKey(user, sheet, "DeepSeek key", "sk-a-revoked-deepseek-key");
    await user.click(sheet.getByRole("button", { name: "Save" }));
    expect(await sheet.findByRole("alert")).toHaveTextContent("DeepSeek refused that key.");
    expect(engine.modelKey.saved).toBeNull();

    await user.clear(sheet.getByLabelText("DeepSeek key"));
    await pasteKey(user, sheet, "DeepSeek key", DEEPSEEK_KEY);
    await user.click(sheet.getByRole("button", { name: "Save" }));
    expect(await section.findByText(/DeepSeek · deepseek-flash/)).toBeInTheDocument();
    expect(document.body.textContent).not.toContain(DEEPSEEK_KEY);
  });

  it("tests a key typed before saving it, says plainly when the provider refuses it, and keeps nothing", async () => {
    const engine = new FakeEngine();
    const { user, section } = await openLanguage(engine);
    const sheet = await sheetOf(user, section, "OpenRouter");

    await pasteKey(user, sheet, "OpenRouter key", "sk-or-v1-revoked-key");
    await user.click(sheet.getByRole("button", { name: "Test" }));

    expect(await sheet.findByRole("alert")).toHaveTextContent("OpenRouter refused that key.");
    expect(sheet.getByLabelText("OpenRouter key")).toHaveValue("sk-or-v1-revoked-key");
    expect(engine.modelKey.saved).toBeNull();
    expect(saves(engine)).toEqual([]);
    expect(section.getByText("Atlas's AI")).toBeInTheDocument();
  });

  it("tests the key in use from its card", async () => {
    const engine = new FakeEngine();
    engine.modelKey.takes.add(CLAUDE_KEY);
    const { user, section } = await openLanguage(engine);
    const sheet = await sheetOf(user, section, "Anthropic");
    await pasteKey(user, sheet, "Anthropic key", CLAUDE_KEY);
    await user.click(sheet.getByRole("button", { name: "Save" }));
    await section.findByText("Your own key");

    await user.click(
      card(section, "Anthropic").getByRole("button", { name: "Test Anthropic key" }),
    );

    expect(await card(section, "Anthropic").findByText("Anthropic took your key.")).toBeVisible();
  });

  it("on the own-key plan with no key, says Atlas waits for one", async () => {
    const engine = new FakeEngine();
    engine.modelKey.onPlan("own-key");
    const { section } = await openLanguage(engine);

    expect(await section.findByText("No key yet")).toBeInTheDocument();
    expect(section.getByText(/Atlas waits until you add one/)).toBeInTheDocument();
    expect(section.queryByRole("list", { name: "Your plan" })).toBeNull();
  });

  it("removes the key and goes back to Atlas's AI", async () => {
    const engine = new FakeEngine();
    engine.modelKey.takes.add(CLAUDE_KEY);
    const { user, section } = await openLanguage(engine);
    const sheet = await sheetOf(user, section, "Anthropic");
    await pasteKey(user, sheet, "Anthropic key", CLAUDE_KEY);
    await user.click(sheet.getByRole("button", { name: "Save" }));
    await section.findByText("Your own key");

    const again = await sheetOf(user, section, "Anthropic", { key: "Change" });
    await user.click(again.getByRole("button", { name: "Remove key" }));

    await waitFor(() => expect(section.getByText("Atlas's AI")).toBeInTheDocument());
    expect(engine.modelKey.saved).toBeNull();
    expect(
      card(section, "Anthropic").getByRole("button", { name: "Set up Anthropic" }),
    ).toBeVisible();
  });

  it("runs the chats on the user's Claude plan once Claude Code is signed in", async () => {
    const { user, section, engine } = await openLanguage();

    await user.click(await section.findByRole("button", { name: "Use Claude" }));

    expect(await section.findByText("Your Claude subscription")).toBeInTheDocument();
    expect(
      await section.findByText(
        /Your chats and Atlas's work run on Claude Max 20x on dana@example\.com, through Claude Code on this Mac\./,
      ),
    ).toBeInTheDocument();
    expect(uses(engine)).toEqual([{ name: "claude", sign_in: "program" }]);
    expect(
      section.getByText(/Only looking at pictures, coding jobs and reruns still need an AI key/),
    ).toBeInTheDocument();
    expect(card(section, "Claude").getByText("In use")).toBeVisible();
  });

  it("says to install Claude Code when Atlas can't find it, and keeps nothing", async () => {
    const engine = new FakeEngine();
    engine.modelKey.claude = "missing";
    const { user, section } = await openLanguage(engine);

    await user.click(await section.findByRole("button", { name: "Use Claude" }));

    const alert = await card(section, "Claude").findByRole("alert");
    expect(alert).toHaveTextContent("Atlas can't find Claude Code on this computer.");
    expect(alert).toHaveTextContent("Install Claude Code, run claude once to sign in");
    expect(alert.querySelector("code")?.textContent).toBe("claude");
    expect(section.getByText("Atlas's AI")).toBeInTheDocument();
  });

  it("signed out, says to run claude once or paste a token from claude setup-token", async () => {
    const engine = new FakeEngine();
    engine.modelKey.claude = "signed-out";
    const { user, section } = await openLanguage(engine);

    await user.click(await section.findByRole("button", { name: "Use Claude" }));

    expect(await card(section, "Claude").findByRole("alert")).toHaveTextContent(
      "On a server, run claude setup-token and paste the token it gives below.",
    );
  });

  it("takes a token from claude setup-token on a server, and never shows it again", async () => {
    const engine = new FakeEngine();
    engine.modelKey.claude = "signed-out";
    engine.modelKey.takesTokens.add(SETUP_TOKEN);
    const { user, section } = await openLanguage(engine);
    const sheet = await sheetOf(user, section, "Claude", {
      key: "Change",
      title: "Your Claude subscription",
    });

    await pasteKey(user, sheet, "Sign-in token", SETUP_TOKEN);
    await user.click(sheet.getByRole("button", { name: "Use it" }));

    expect(await section.findByText("Your Claude subscription")).toBeInTheDocument();
    expect(section.getByText(/signed in with your token/)).toBeInTheDocument();
    expect(engine.modelKey.token).toBe(SETUP_TOKEN);
    expect(uses(engine)).toEqual([{ name: "claude", token: SETUP_TOKEN }]);
    expect(screen.queryByRole("dialog", { name: "Your Claude subscription" })).toBeNull();
    expect(document.body.textContent).not.toContain(SETUP_TOKEN);
  });

  it("switches the chats back to a key when one is saved or used, and on Stop using", async () => {
    const engine = new FakeEngine();
    engine.modelKey.takes.add(CLAUDE_KEY);
    const { user, section } = await openLanguage(engine);
    await user.click(await section.findByRole("button", { name: "Use Claude" }));
    await section.findByText("Your Claude subscription");

    const sheet = await sheetOf(user, section, "Anthropic");
    await pasteKey(user, sheet, "Anthropic key", CLAUDE_KEY);
    await user.click(sheet.getByRole("button", { name: "Save" }));
    expect(await section.findByText("Your own key")).toBeInTheDocument();

    await user.click(section.getByRole("button", { name: "Use Claude" }));
    expect(
      await section.findByText(/coding jobs and reruns run on your Anthropic key/),
    ).toBeInTheDocument();
    await user.click(card(section, "Anthropic").getByRole("button", { name: "Use Anthropic" }));
    await waitFor(() => expect(section.getByText("Your own key")).toBeInTheDocument());

    await user.click(section.getByRole("button", { name: "Use Claude" }));
    await section.findByText("Your Claude subscription");
    await user.click(section.getByRole("button", { name: "Stop using" }));
    await waitFor(() => expect(section.getByText("Your own key")).toBeInTheDocument());
  });

  it("names each plan by the account its program on this Mac is signed in to", async () => {
    const { user, section } = await openLanguage();

    expect(
      await card(section, "Claude").findByText(
        /Claude Max 20x on dana@example\.com, through Claude Code on this Mac/,
      ),
    ).toBeVisible();
    expect(
      card(section, "ChatGPT").getByText(
        /ChatGPT Plus on dana@example\.com, through Codex on this Mac/,
      ),
    ).toBeVisible();
    await user.click(section.getByRole("button", { name: "Use Claude" }));
    expect(
      await section.findByText(/through Claude Code on this Mac\. Only looking at pictures/),
    ).toBeInTheDocument();
  });

  it("names the plan, not an account, while its program is signed out", async () => {
    const engine = new FakeEngine();
    engine.modelKey.claude = "signed-out";
    const { section } = await openLanguage(engine);

    expect(
      await card(section, "Claude").findByText(/Pro or Max, through Claude Code on this Mac/),
    ).toBeVisible();
  });

  it.each([
    ["an engine on another computer", { server: ELSEWHERE }, "this computer"],
    ["Linux", { platform: "linux" }, "this computer"],
    // An engine on this PC, in WSL or Docker, answers on its own address too.
    ["Windows", { platform: "win32" }, "this PC"],
  ])("names the engine's computer for %s", async (_, where, computer) => {
    const { user, section } = await openLanguage(new FakeEngine(), where);

    expect(
      await card(section, "Claude").findByText(
        new RegExp(`dana@example\\.com, through Claude Code on ${computer}`),
      ),
    ).toBeVisible();
    const sheet = await sheetOf(user, section, "My own model", { title: "My own model" });
    expect(
      sheet.getByText(
        new RegExp(
          `Ollama, LM Studio, llama.cpp or vLLM, on ${computer} or another on your network`,
        ),
      ),
    ).toBeVisible();
  });

  it("Use a different account signs Claude Code in for Atlas alone, and the chats run on it", async () => {
    const fake = new FakeSelfHosting();
    const { user, section, engine } = await openLanguage(new FakeEngine(), { selfHosting: fake });
    const sheet = await sheetOf(user, section, "Claude", {
      key: "Change",
      title: "Your Claude subscription",
    });
    expect(
      sheet.getAllByRole("listitem").map((row) => row.querySelector("b")?.textContent),
    ).toEqual(["Use my Claude subscription", "An account for Atlas alone", "Sign-in token"]);
    expect(
      await sheet.findByText(
        "Claude Max 20x on dana@example.com, the account Claude Code on this Mac is signed in to. No key needed.",
      ),
    ).toBeVisible();
    expect(
      sheet.getByText(
        "Sign in to another Claude account just for Atlas. Claude Code in your terminal stays signed in as it is.",
      ),
    ).toBeVisible();

    await user.click(sheet.getByRole("button", { name: "Use a different account" }));

    expect(await sheet.findByText("Finish in the browser window that opened.")).toBeVisible();
    expect(fake.signIns).toEqual([["claude", "atlas"]]);
    engine.modelKey.claudeForAtlas = { email: "sam@example.com", plan: "Claude Pro" };
    await act(async () => fake.signInEnds("claude"));

    expect(
      await section.findByText(
        /Your chats and Atlas's work run on Claude Pro on sam@example\.com, through Claude Code on this Mac\./,
      ),
    ).toBeInTheDocument();
    expect(
      await card(section, "Claude").findByText(
        /Claude Pro on sam@example\.com, through Claude Code/,
      ),
    ).toBeVisible();
    expect(screen.queryByRole("dialog", { name: "Your Claude subscription" })).toBeNull();
    expect(fake.plans.claude).toBe("signed-in");

    const again = await sheetOf(user, section, "Claude", {
      key: "Change",
      title: "Your Claude subscription",
    });
    expect(
      again.getByText(
        "Claude Pro on sam@example.com. Claude Code in your terminal stays signed in as it is.",
      ),
    ).toBeVisible();
    await user.click(again.getByRole("button", { name: "Use it" }));
    expect(
      await section.findByText(/run on Claude Max 20x on dana@example\.com, through Claude Code/),
    ).toBeInTheDocument();
    expect(uses(engine)).toEqual([
      { name: "claude", sign_in: "atlas" },
      { name: "claude", sign_in: "program" },
    ]);
  });

  it("Use a different account for ChatGPT signs Codex in for Atlas alone", async () => {
    const fake = new FakeSelfHosting();
    const { user, section, engine } = await openLanguage(new FakeEngine(), { selfHosting: fake });
    const sheet = await sheetOf(user, section, "ChatGPT", {
      key: "Change",
      title: "Your ChatGPT subscription",
    });

    await user.click(sheet.getByRole("button", { name: "Use a different account" }));
    engine.modelKey.codexForAtlas = { email: "sam@example.com", plan: "ChatGPT Pro" };
    await act(async () => fake.signInEnds("chatgpt"));

    expect(
      await section.findByText(
        /run on ChatGPT Pro on sam@example\.com, through Codex on this Mac\./,
      ),
    ).toBeInTheDocument();
    expect(fake.signIns).toEqual([["chatgpt", "atlas"]]);
    expect(uses(engine)).toEqual([{ name: "chatgpt", sign_in: "atlas" }]);
  });

  it("a sign-in for Atlas alone that stops keeps the chats where they were", async () => {
    const fake = new FakeSelfHosting();
    const { user, section, engine } = await openLanguage(new FakeEngine(), { selfHosting: fake });
    const sheet = await sheetOf(user, section, "Claude", {
      key: "Change",
      title: "Your Claude subscription",
    });

    await user.click(sheet.getByRole("button", { name: "Use a different account" }));
    await user.click(await sheet.findByRole("button", { name: "Stop" }));

    expect(fake.cancelled).toEqual(["claude"]);
    expect(await sheet.findByRole("button", { name: "Use a different account" })).toBeEnabled();
    expect(uses(engine)).toEqual([]);
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("offers no account for Atlas alone with Atlas on another computer", async () => {
    const { user, section } = await openLanguage(new FakeEngine(), {
      server: ELSEWHERE,
      selfHosting: new FakeSelfHosting(),
    });
    const chatgpt = await section.findByRole("listitem", { name: "ChatGPT" });
    expect(within(chatgpt).queryByRole("button", { name: "Change ChatGPT" })).toBeNull();

    const sheet = await sheetOf(user, section, "Claude", {
      key: "Change",
      title: "Your Claude subscription",
    });

    expect(sheet.queryByText("An account for Atlas alone")).toBeNull();
    expect(sheet.queryByRole("button", { name: "Use a different account" })).toBeNull();
  });

  it("tests a plan by asking its program on the engine's computer, without a turn", async () => {
    const engine = new FakeEngine();
    const { user, section } = await openLanguage(engine);

    await user.click(await section.findByRole("button", { name: "Test Claude key" }));
    expect(
      await card(section, "Claude").findByText(
        "Claude Code is signed in to your plan on this Mac.",
      ),
    ).toBeVisible();

    engine.modelKey.codex = "missing";
    await user.click(section.getByRole("button", { name: "Test ChatGPT key" }));
    const said = await card(section, "ChatGPT").findByText(/Codex isn't on this Mac/);
    expect(said.querySelector("code")?.textContent).toContain("codex/install.sh");
    expect(engine.requests.some((each) => each.method === "model_key.use_subscription")).toBe(
      false,
    );
  });

  it("runs the chats on the user's ChatGPT plan once Codex is signed in", async () => {
    const { user, section, engine } = await openLanguage();

    await user.click(await section.findByRole("button", { name: "Use ChatGPT" }));

    expect(await section.findByText("Your ChatGPT subscription")).toBeInTheDocument();
    expect(
      await section.findByText(
        /Your chats and Atlas's work run on ChatGPT Plus on dana@example\.com, through Codex/,
      ),
    ).toBeInTheDocument();
    expect(card(section, "ChatGPT").getByText("In use")).toBeVisible();
    expect(card(section, "Claude").getByRole("button", { name: "Use Claude" })).toBeVisible();
    expect(engine.modelKey.view.subscription?.name).toBe("chatgpt");
  });

  it.each([
    [
      "missing",
      "Atlas can't find Codex on this computer.",
      "curl -fsSL https://chatgpt.com/codex/install.sh | sh -s -- --release 0.172.0",
    ],
    ["signed-out", "Codex isn't signed in.", "codex login"],
    ["api-key", "signed in with an API key, not a ChatGPT plan", "codex logout"],
  ] as const)(
    "says what to do when Codex is %s, and keeps nothing",
    async (found, said, command) => {
      const engine = new FakeEngine();
      engine.modelKey.codex = found;
      const { user, section } = await openLanguage(engine);

      await user.click(await section.findByRole("button", { name: "Use ChatGPT" }));

      const alert = await card(section, "ChatGPT").findByRole("alert");
      expect(alert).toHaveTextContent(said);
      expect([...alert.querySelectorAll("code")].map((code) => code.textContent)).toContain(
        command,
      );
      expect(section.getByText("Atlas's AI")).toBeInTheDocument();
    },
  );

  it("names a Codex that isn't the version Atlas was checked with", async () => {
    const engine = new FakeEngine();
    engine.modelKey.codexNote = "Atlas was checked with Codex 0.172.0; this computer has 0.180.1.";
    const { user, section } = await openLanguage(engine);

    await user.click(await section.findByRole("button", { name: "Use ChatGPT" }));

    expect(await section.findByText(/this computer has 0\.180\.1/)).toBeInTheDocument();
  });

  it("leaves one plan for the other, and goes back to Atlas's AI on Stop using", async () => {
    const { user, section } = await openLanguage();
    await user.click(await section.findByRole("button", { name: "Use Claude" }));
    await section.findByText("Your Claude subscription");

    await user.click(section.getByRole("button", { name: "Use ChatGPT" }));

    expect(await section.findByText("Your ChatGPT subscription")).toBeInTheDocument();
    expect(section.queryByText("Your Claude subscription")).toBeNull();
    await user.click(section.getByRole("button", { name: "Stop using" }));
    await waitFor(() => expect(section.getByText("Atlas's AI")).toBeInTheDocument());
  });

  describe("my own model", () => {
    const openServer = (
      user: Parameters<typeof sheetOf>[0],
      section: Parameters<typeof sheetOf>[1],
      key = "Set up",
    ) => sheetOf(user, section, "My own model", { key, title: "My own model" });

    it("asks for the server's address, a model and a key only if it asks for one", async () => {
      const { user, section } = await openLanguage();
      const sheet = await openServer(user, section);

      expect(sheet.getByRole("textbox", { name: "Address" })).toHaveAttribute(
        "placeholder",
        "http://localhost:11434",
      );
      expect(sheet.getByRole("combobox", { name: "Model" })).toHaveValue("qwen3:4b");
      expect(
        sheet.getByText("One your server has that can call tools. Atlas tries it before saving."),
      ).toBeVisible();
      expect(sheet.getByLabelText("Key")).toHaveAttribute("type", "password");
      expect(sheet.getByText("Only if your server asks for one.")).toBeVisible();
      expect(sheet.queryByRole("link")).toBeNull();
      expect(sheet.getByRole("button", { name: "Save" })).toBeDisabled();
    });

    it("saves with no key once the server answers, and says what Atlas can't do on the model", async () => {
      const engine = new FakeEngine();
      engine.modelKey.servers.set("http://localhost:11434", ["qwen3:4b", "qwen3:8b"]);
      engine.modelKey.serverNotes = [NO_PICTURES];
      const { user, section } = await openLanguage(engine);
      const sheet = await openServer(user, section);

      await user.type(sheet.getByRole("textbox", { name: "Address" }), "http://localhost:11434");
      await user.click(sheet.getByRole("button", { name: "Save" }));

      const runsOn = within(section.getByRole("region", { name: "Runs on" }));
      expect(await runsOn.findByText("Your own model")).toBeInTheDocument();
      expect(runsOn.getByText(/qwen3:4b at http:\/\/localhost:11434\. Saved/)).toBeInTheDocument();
      expect(runsOn.getByText(NO_PICTURES)).toBeInTheDocument();
      expect(runsOn.getByRole("button", { name: "Remove" })).toBeInTheDocument();
      expect(card(section, "My own model").getByText("In use")).toBeVisible();
      expect(
        card(section, "My own model").getByText(/qwen3:4b at http:\/\/localhost:11434/),
      ).toBeVisible();
      expect(await screen.findByText("Atlas now runs on your own model.")).toBeInTheDocument();
      expect(saves(engine)).toEqual([
        { provider: "model-server", model: "qwen3:4b", address: "http://localhost:11434", key: "" },
      ]);
    });

    it("keeps the server's key for another model at the same address, never for another", async () => {
      const engine = new FakeEngine();
      engine.modelKey.servers.set("http://localhost:11434", ["qwen3:4b", "qwen3:8b"]);
      engine.modelKey.servers.set("http://192.168.1.20:11434", ["qwen3:8b"]);
      const { user, section } = await openLanguage(engine);
      const runsOn = within(section.getByRole("region", { name: "Runs on" }));
      const first = await openServer(user, section);
      await user.type(first.getByRole("textbox", { name: "Address" }), "http://localhost:11434");
      await user.type(first.getByLabelText("Key"), "vllm-token");
      await user.click(first.getByRole("button", { name: "Save" }));
      expect(await runsOn.findByText(/qwen3:4b at http:\/\/localhost:11434/)).toBeInTheDocument();

      const second = await openServer(user, section, "Change");
      await typeModel(user, second, "qwen3:8b");
      await user.click(second.getByRole("button", { name: "Save" }));
      expect(await runsOn.findByText(/qwen3:8b at http:\/\/localhost:11434/)).toBeInTheDocument();

      const third = await openServer(user, section, "Change");
      await user.clear(third.getByRole("textbox", { name: "Address" }));
      await user.type(third.getByRole("textbox", { name: "Address" }), "http://192.168.1.20:11434");
      await user.click(third.getByRole("button", { name: "Save" }));
      expect(await runsOn.findByText(/qwen3:8b at http:\/\/192\.168\.1\.20/)).toBeInTheDocument();
      expect(card(section, "My own model").getByText(/Sent to 192\.168\.1\.20/)).toBeVisible();

      expect(saves(engine).map((each) => each.key)).toEqual(["vllm-token", null, ""]);
    });

    it("says while it checks that a model without a graphics card can take minutes", async () => {
      const engine = new FakeEngine();
      const { user, section } = await openLanguage(engine);
      engine.handlers["model_key.save"] = () => undefined;
      const sheet = await openServer(user, section);

      await user.type(sheet.getByRole("textbox", { name: "Address" }), "localhost:11434");
      await user.click(sheet.getByRole("button", { name: "Save" }));

      expect(
        await sheet.findByRole("button", { name: "Checking your model server…" }),
      ).toBeDisabled();
      expect(
        sheet.getByText(/A model on a computer without a graphics card can take a few minutes/),
      ).toBeVisible();
    });

    it("says plainly when the server has no such model, the command set as code, and keeps nothing", async () => {
      const engine = new FakeEngine();
      engine.modelKey.servers.set("http://localhost:11434", ["llama3.1:8b"]);
      const { user, section } = await openLanguage(engine);
      const sheet = await openServer(user, section);

      await user.type(sheet.getByRole("textbox", { name: "Address" }), "http://localhost:11434");
      await user.click(sheet.getByRole("button", { name: "Save" }));

      const alert = await sheet.findByRole("alert");
      expect(alert).toHaveTextContent(
        "Your model server has no model named qwen3:4b. It has llama3.1:8b.",
      );
      expect(alert.querySelector("code")?.textContent).toBe("ollama pull qwen3:4b");
      expect(engine.modelKey.saved).toBeNull();
      expect(section.getByText("Atlas's AI")).toBeInTheDocument();
    });

    it("says plainly when nothing answers at the address", async () => {
      const { user, section } = await openLanguage();
      const sheet = await openServer(user, section);

      await user.type(sheet.getByRole("textbox", { name: "Address" }), "http://localhost:1234");
      await user.click(sheet.getByRole("button", { name: "Save" }));

      expect(await sheet.findByRole("alert")).toHaveTextContent(
        "Atlas couldn't reach a model server at http://localhost:1234. Check it's running, and that the address and port are the ones it prints.",
      );
      expect(section.getByText("Atlas's AI")).toBeInTheDocument();
    });

    it("sends no address with another provider's key", async () => {
      const engine = new FakeEngine();
      engine.modelKey.takes.add(CLAUDE_KEY);
      const { user, section } = await openLanguage(engine);
      const server = await openServer(user, section);
      await user.type(server.getByRole("textbox", { name: "Address" }), "http://localhost:11434");
      await user.click(server.getByRole("button", { name: "Close" }));

      const sheet = await sheetOf(user, section, "Anthropic");
      expect(sheet.queryByRole("textbox", { name: "Address" })).toBeNull();
      await pasteKey(user, sheet, "Anthropic key", CLAUDE_KEY);
      await user.click(sheet.getByRole("button", { name: "Save" }));

      expect(await section.findByText(/Anthropic · claude-sonnet-5-5/)).toBeInTheDocument();
      expect(saves(engine)).toEqual([
        { provider: "anthropic", model: "claude-sonnet-5-5", key: CLAUDE_KEY },
      ]);
    });

    it("tests the saved server again from its card", async () => {
      const engine = new FakeEngine();
      engine.modelKey.servers.set("http://localhost:11434", ["qwen3:4b"]);
      const { user, section } = await openLanguage(engine);
      const sheet = await openServer(user, section);
      await user.type(sheet.getByRole("textbox", { name: "Address" }), "http://localhost:11434");
      await user.click(sheet.getByRole("button", { name: "Save" }));
      await card(section, "My own model").findByText("In use");

      await user.click(section.getByRole("button", { name: "Test My own model key" }));

      expect(
        await card(section, "My own model").findByText("Your model server answered with qwen3:4b."),
      ).toBeVisible();
    });
  });
});
