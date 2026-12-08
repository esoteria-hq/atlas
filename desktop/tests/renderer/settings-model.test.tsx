// Settings › Model (model_key.get, model_key.save, model_key.remove, model_key.use_subscription,
// model_key.leave_subscription): whose AI Atlas runs on; saving the user's own key for a provider
// and model, the key emptied from the page once kept and never shown again; a key the provider
// refuses said in its words, nothing kept; on the own-key plan with no key, that Atlas waits for
// one; Remove key back to Atlas's AI; and the user's Claude subscription for their chats, checked
// signed in first, what's missing said plainly, a token from `claude setup-token` taken on a
// server and never shown again, and switching back to a key; and their ChatGPT subscription the
// same way through Codex, choosing one leaving the other; each named by the account its program is
// signed in to, and Use a different account signing the program in to another for Atlas alone,
// on this computer only; and the user's own model server, by its
// address and model with a key only if it asks for one, checked before it is kept, what Atlas can't
// do on it said beside it. The model choice is settings-model-choice.test.tsx's.
import { act, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { FakeEngine } from "./fake-engine";
import { FakeSelfHosting } from "./fake-self-hosting";
import {
  CLAUDE_KEY,
  ELSEWHERE,
  offered,
  openModel,
  pasteKey,
  saves,
  typeModel,
  uses,
} from "./settings-model-page";

const DEEPSEEK_KEY = "sk-deepseek-the-users-own-key";
const GEMINI_KEY = "AIzaSy-the-users-own-gemini-key";
const GEMINI_FREE =
  "Free up to Google's limits on calls a minute and a day. On the free tier, Google may use what Atlas sends to improve its products.";
const SETUP_TOKEN = "sk-ant-oat01-the-users-own-setup-token";
const PROVIDERS = [
  "OpenAI",
  "Anthropic",
  "OpenRouter",
  "DeepSeek",
  "Kimi",
  "Gemini",
  "My own model",
];
const NO_PICTURES =
  "qwen3:4b can't take pictures, so Atlas can't look at web pages or pictures you send it.";

describe("Settings › Model", () => {
  it("on Atlas's plan, runs on Atlas's AI until a key is saved", async () => {
    const engine = new FakeEngine();
    engine.modelKey.onPlan("atlas-key");
    const { section } = await openModel(engine);

    expect(await section.findByText("Atlas's AI")).toBeInTheDocument();
    expect(section.getByText("Included in your plan.")).toBeInTheDocument();
  });

  it("with no gateway, runs on the key in Atlas's key file, which no plan includes", async () => {
    const { section } = await openModel();

    expect(await section.findByText("Atlas's AI")).toBeInTheDocument();
    expect(section.getByText("On the AI key this Atlas was set up with.")).toBeInTheDocument();
    expect(section.queryByText("Included in your plan.")).toBeNull();
  });

  it("with no gateway and no key anywhere, says to add a key or choose a subscription", async () => {
    const engine = new FakeEngine();
    engine.modelKey.noKeyFile();
    const { section } = await openModel(engine);

    expect(await section.findByText("No key yet")).toBeInTheDocument();
    expect(
      section.getByText(
        "Add an AI key below, or choose your Claude or ChatGPT subscription. Atlas waits until then.",
      ),
    ).toBeInTheDocument();
    expect(section.queryByText("Included in your plan.")).toBeNull();
  });

  it("is four groups: Runs on, each subscription, then Your own key with a row per field", async () => {
    const { section } = await openModel();

    const runsOn = within(await section.findByRole("region", { name: "Runs on" }));
    const claude = within(section.getByRole("region", { name: "Claude subscription" }));
    const chatgpt = within(section.getByRole("region", { name: "ChatGPT subscription" }));
    const own = within(section.getByRole("region", { name: "Your own key" }));
    expect(runsOn.getAllByRole("listitem")).toHaveLength(1);
    expect(
      claude.getAllByRole("listitem").map((row) => row.querySelector("b")?.textContent),
    ).toEqual(["Use my Claude subscription", "Sign-in token"]);
    expect(
      chatgpt.getAllByRole("listitem").map((row) => row.querySelector("b")?.textContent),
    ).toEqual(["Use my ChatGPT subscription"]);
    expect(chatgpt.queryByLabelText("Sign-in token")).toBeNull();
    expect(own.getAllByRole("listitem").map((row) => row.querySelector("b")?.textContent)).toEqual([
      "Provider",
      "Model",
      "OpenAI key",
    ]);
  });

  it("saves the user's own key for the provider and model they choose", async () => {
    const engine = new FakeEngine();
    engine.modelKey.takes.add(CLAUDE_KEY);
    const { user, section } = await openModel(engine);
    const form = within(await section.findByRole("form", { name: "Your own key" }));

    await user.selectOptions(form.getByRole("combobox", { name: "Provider" }), "Anthropic");
    expect(form.getByRole("combobox", { name: "Model" })).toHaveValue("claude-sonnet-5-5");
    await pasteKey(user, form, "Anthropic", CLAUDE_KEY);
    await user.click(form.getByRole("button", { name: "Save" }));

    expect(await section.findByText("Your own key")).toBeInTheDocument();
    expect(section.getByText(/Anthropic · claude-sonnet-5-5/)).toBeInTheDocument();
    expect(engine.modelKey.saved).toBe(CLAUDE_KEY);
    expect(form.getByLabelText("Anthropic key")).toHaveValue("");
    expect(document.body.textContent).not.toContain(CLAUDE_KEY);
  });

  it("offers DeepSeek and Kimi, each with its models and where to make a key", async () => {
    const { user, section } = await openModel();
    const form = within(await section.findByRole("form", { name: "Your own key" }));
    const provider = form.getByRole("combobox", { name: "Provider" });

    expect(
      within(provider)
        .getAllByRole("option")
        .map((each) => each.textContent),
    ).toEqual(PROVIDERS);
    await user.selectOptions(provider, "DeepSeek");
    expect(form.getByRole("combobox", { name: "Model" })).toHaveValue("deepseek-flash");
    expect(offered(form)).toEqual([
      "deepseek-flash (recommended)",
      "deepseek-v4-pro",
      "Another model…",
    ]);
    expect(form.getByText("Make one at https://platform.deepseek.com/api_keys")).toBeVisible();
    await user.selectOptions(provider, "Kimi");
    expect(form.getByRole("combobox", { name: "Model" })).toHaveValue("kimi-k3.1-pro");
    expect(offered(form)).toEqual([
      "kimi-k3.1-pro (recommended)",
      "kimi-k3.1-pro-highspeed",
      "kimi-k3",
      "Another model…",
    ]);
    expect(form.getByText("Make one at https://platform.kimi.ai/console/api-keys")).toBeVisible();
  });

  it("offers Gemini's free models first, where to make a key, and what its free tier asks", async () => {
    const { user, section } = await openModel();
    const form = within(await section.findByRole("form", { name: "Your own key" }));
    const provider = form.getByRole("combobox", { name: "Provider" });

    expect(
      within(provider)
        .getAllByRole("option")
        .map((each) => each.textContent),
    ).toEqual(PROVIDERS);
    await user.selectOptions(provider, "Gemini");
    const model = form.getByRole("combobox", { name: "Model" });
    expect(model).toHaveValue("gemini-3.5-flash-lite");
    expect(offered(form)).toEqual([
      "gemini-3.5-flash-lite (recommended)",
      "gemini-3.8-flash",
      "gemini-4-hydrogen",
      "Another model…",
    ]);
    expect(form.getByText("Make one at https://aistudio.google.com/apikey")).toBeVisible();
    expect(form.getByText(GEMINI_FREE)).toBeVisible();
    await user.selectOptions(provider, "Kimi");
    expect(form.queryByText(GEMINI_FREE)).toBeNull();
  });

  it("saves the user's own Gemini key, and says plainly when Google refuses one", async () => {
    const engine = new FakeEngine();
    engine.modelKey.takes.add(GEMINI_KEY);
    const { user, section } = await openModel(engine);
    const form = within(await section.findByRole("form", { name: "Your own key" }));
    await user.selectOptions(form.getByRole("combobox", { name: "Provider" }), "Gemini");

    await pasteKey(user, form, "Gemini", "AIza-a-deleted-gemini-key");
    await user.click(form.getByRole("button", { name: "Save" }));
    expect(await form.findByRole("alert")).toHaveTextContent("Gemini refused that key.");
    expect(engine.modelKey.saved).toBeNull();

    await user.clear(form.getByLabelText("Gemini key"));
    await pasteKey(user, form, "Gemini", GEMINI_KEY);
    await user.click(form.getByRole("button", { name: "Save" }));
    expect(await section.findByText(/Gemini · gemini-3.5-flash-lite/)).toBeInTheDocument();
    expect(engine.modelKey.saved).toBe(GEMINI_KEY);
    expect(document.body.textContent).not.toContain(GEMINI_KEY);
  });

  it("changes only the model on the saved key, without the key pasted again", async () => {
    const engine = new FakeEngine();
    engine.modelKey.takes.add(GEMINI_KEY);
    const { user, section } = await openModel(engine);
    const form = within(await section.findByRole("form", { name: "Your own key" }));
    await user.selectOptions(form.getByRole("combobox", { name: "Provider" }), "Gemini");
    await pasteKey(user, form, "Gemini", GEMINI_KEY);
    await user.click(form.getByRole("button", { name: "Save" }));
    expect(await section.findByText(/Gemini · gemini-3.5-flash-lite/)).toBeInTheDocument();

    await user.selectOptions(form.getByRole("combobox", { name: "Model" }), "gemini-3.8-flash");
    expect(form.getByLabelText("Gemini key")).toHaveValue("");
    expect(form.getByLabelText("Gemini key")).toHaveAttribute(
      "placeholder",
      "Leave empty to keep your saved key",
    );
    await user.click(form.getByRole("button", { name: "Save" }));

    expect(await section.findByText(/Gemini · gemini-3.8-flash/)).toBeInTheDocument();
    expect(saves(engine).at(-1)).toEqual({
      provider: "gemini",
      model: "gemini-3.8-flash",
      key: null,
    });
    expect(engine.modelKey.saved).toBe(GEMINI_KEY);
  });

  it("asks for the new provider's own key when the provider changes", async () => {
    const engine = new FakeEngine();
    engine.modelKey.takes.add(GEMINI_KEY);
    const { user, section } = await openModel(engine);
    const form = within(await section.findByRole("form", { name: "Your own key" }));
    await user.selectOptions(form.getByRole("combobox", { name: "Provider" }), "Gemini");
    await pasteKey(user, form, "Gemini", GEMINI_KEY);
    await user.click(form.getByRole("button", { name: "Save" }));
    expect(await section.findByText(/Gemini · gemini-3.5-flash-lite/)).toBeInTheDocument();

    await user.selectOptions(form.getByRole("combobox", { name: "Provider" }), "Anthropic");

    expect(form.getByLabelText("Anthropic key")).toHaveAttribute("placeholder", "");
    expect(form.getByRole("button", { name: "Save" })).toBeDisabled();
  });

  it("saves the user's own DeepSeek key, and says plainly when DeepSeek refuses one", async () => {
    const engine = new FakeEngine();
    engine.modelKey.takes.add(DEEPSEEK_KEY);
    const { user, section } = await openModel(engine);
    const form = within(await section.findByRole("form", { name: "Your own key" }));
    await user.selectOptions(form.getByRole("combobox", { name: "Provider" }), "DeepSeek");

    await pasteKey(user, form, "DeepSeek", "sk-a-revoked-deepseek-key");
    await user.click(form.getByRole("button", { name: "Save" }));
    expect(await form.findByRole("alert")).toHaveTextContent("DeepSeek refused that key.");
    expect(engine.modelKey.saved).toBeNull();

    await user.clear(form.getByLabelText("DeepSeek key"));
    await pasteKey(user, form, "DeepSeek", DEEPSEEK_KEY);
    await user.click(form.getByRole("button", { name: "Save" }));
    expect(await section.findByText(/DeepSeek · deepseek-flash/)).toBeInTheDocument();
    expect(engine.modelKey.saved).toBe(DEEPSEEK_KEY);
    expect(document.body.textContent).not.toContain(DEEPSEEK_KEY);
  });

  it("says plainly when the provider refuses the key, and keeps nothing", async () => {
    const engine = new FakeEngine();
    const { user, section } = await openModel(engine);
    const form = within(await section.findByRole("form", { name: "Your own key" }));

    await user.selectOptions(form.getByRole("combobox", { name: "Provider" }), "OpenRouter");
    await pasteKey(user, form, "OpenRouter", "sk-or-v1-revoked-key");
    await user.click(form.getByRole("button", { name: "Save" }));

    expect(await form.findByRole("alert")).toHaveTextContent("OpenRouter refused that key.");
    expect(engine.modelKey.saved).toBeNull();
    expect(section.getByText("Atlas's AI")).toBeInTheDocument();
  });

  it("on the own-key plan with no key, says Atlas waits for one", async () => {
    const engine = new FakeEngine();
    engine.modelKey.onPlan("own-key");
    const { section } = await openModel(engine);

    expect(await section.findByText("No key yet")).toBeInTheDocument();
    expect(section.getByText(/Atlas waits until you add one/)).toBeInTheDocument();
  });

  it("removes the key and goes back to Atlas's AI", async () => {
    const engine = new FakeEngine();
    engine.modelKey.takes.add(CLAUDE_KEY);
    const { user, section } = await openModel(engine);
    const form = within(await section.findByRole("form", { name: "Your own key" }));
    await user.selectOptions(form.getByRole("combobox", { name: "Provider" }), "Anthropic");
    await pasteKey(user, form, "Anthropic", CLAUDE_KEY);
    await user.click(form.getByRole("button", { name: "Save" }));
    await section.findByText("Your own key");

    await user.click(section.getByRole("button", { name: "Remove key" }));

    await waitFor(() => expect(section.getByText("Atlas's AI")).toBeInTheDocument());
    expect(engine.modelKey.saved).toBeNull();
  });

  it("runs the chats on the user's Claude subscription once Claude Code is signed in", async () => {
    const { user, section, engine } = await openModel();
    const form = within(await section.findByRole("form", { name: "Your Claude subscription" }));

    await user.click(form.getByRole("button", { name: "Use it" }));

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
    expect(form.getByRole("button", { name: "Check again" })).toBeInTheDocument();
  });

  it("says to install Claude Code when Atlas can't find it, and keeps nothing", async () => {
    const engine = new FakeEngine();
    engine.modelKey.claude = "missing";
    const { user, section } = await openModel(engine);
    const form = within(await section.findByRole("form", { name: "Your Claude subscription" }));

    await user.click(form.getByRole("button", { name: "Use it" }));

    const alert = await form.findByRole("alert");
    expect(alert).toHaveTextContent("Atlas can't find Claude Code on this computer.");
    expect(alert).toHaveTextContent("Install Claude Code, run claude once to sign in");
    expect(alert.querySelector("code")?.textContent).toBe("claude");
    expect(section.getByText("Atlas's AI")).toBeInTheDocument();
  });

  it("signed out, says to run claude once or paste a token from claude setup-token", async () => {
    const engine = new FakeEngine();
    engine.modelKey.claude = "signed-out";
    const { user, section } = await openModel(engine);
    const form = within(await section.findByRole("form", { name: "Your Claude subscription" }));

    expect(
      form.getByText(
        "Atlas runs on your Claude Pro or Max plan, through Claude Code on this Mac. No key needed.",
      ),
    ).toBeVisible();
    await user.click(form.getByRole("button", { name: "Use it" }));

    expect(await form.findByRole("alert")).toHaveTextContent(
      "On a server, run claude setup-token and paste the token it gives below.",
    );
  });

  it("takes a token from claude setup-token on a server, and never shows it again", async () => {
    const engine = new FakeEngine();
    engine.modelKey.claude = "signed-out";
    engine.modelKey.takesTokens.add(SETUP_TOKEN);
    const { user, section } = await openModel(engine);
    const form = within(await section.findByRole("form", { name: "Your Claude subscription" }));

    await user.type(form.getByLabelText("Sign-in token"), SETUP_TOKEN);
    await user.click(form.getByRole("button", { name: "Use it" }));

    expect(await section.findByText("Your Claude subscription")).toBeInTheDocument();
    expect(section.getByText(/signed in with your token/)).toBeInTheDocument();
    expect(engine.modelKey.token).toBe(SETUP_TOKEN);
    expect(form.getByLabelText("Sign-in token")).toHaveValue("");
    expect(document.body.textContent).not.toContain(SETUP_TOKEN);
  });

  it("switches the chats back to a key when one is saved, or to Atlas's AI on Stop using", async () => {
    const engine = new FakeEngine();
    engine.modelKey.takes.add(CLAUDE_KEY);
    const { user, section } = await openModel(engine);
    const claude = within(await section.findByRole("form", { name: "Your Claude subscription" }));
    await user.click(claude.getByRole("button", { name: "Use it" }));
    await section.findByText("Your Claude subscription");

    const own = within(section.getByRole("form", { name: "Your own key" }));
    await user.selectOptions(own.getByRole("combobox", { name: "Provider" }), "Anthropic");
    await user.type(own.getByLabelText("Anthropic key"), CLAUDE_KEY);
    await user.click(own.getByRole("button", { name: "Save" }));

    expect(await section.findByText("Your own key")).toBeInTheDocument();
    await user.click(claude.getByRole("button", { name: "Use it" }));
    expect(
      await section.findByText(/coding jobs and reruns run on your Anthropic key/),
    ).toBeInTheDocument();

    await user.click(section.getByRole("button", { name: "Stop using" }));

    await waitFor(() => expect(section.getByText("Your own key")).toBeInTheDocument());
  });

  it("names this Mac where Claude Code and Codex run when Atlas runs on this Mac", async () => {
    const { user, section } = await openModel();
    const claude = within(await section.findByRole("form", { name: "Your Claude subscription" }));
    const chatgpt = within(section.getByRole("form", { name: "Your ChatGPT subscription" }));

    expect(
      await claude.findByText(
        "Claude Max 20x on dana@example.com, the account Claude Code on this Mac is signed in to. No key needed.",
      ),
    ).toBeVisible();
    expect(
      chatgpt.getByText(
        "ChatGPT Plus on dana@example.com, the account Codex on this Mac is signed in to. No key needed.",
      ),
    ).toBeVisible();
    await user.click(claude.getByRole("button", { name: "Use it" }));
    expect(
      await section.findByText(/through Claude Code on this Mac\. Only looking at pictures/),
    ).toBeInTheDocument();
  });

  it.each([
    ["an engine on another computer", { server: ELSEWHERE }, "this computer"],
    ["Linux", { platform: "linux" }, "this computer"],
    ["Windows", { platform: "win32" }, "this PC"],
  ])("names the engine's computer for %s", async (_, where, computer) => {
    const { user, section } = await openModel(new FakeEngine(), where);
    const claude = within(await section.findByRole("form", { name: "Your Claude subscription" }));
    const own = within(section.getByRole("form", { name: "Your own key" }));

    expect(
      await claude.findByText(
        `Claude Max 20x on dana@example.com, the account Claude Code on ${computer} is signed in to. No key needed.`,
      ),
    ).toBeVisible();
    await user.selectOptions(own.getByRole("combobox", { name: "Provider" }), "My own model");
    expect(
      own.getByText(
        `Where your model server answers: Ollama, LM Studio, llama.cpp or vLLM, on ${computer} or another on your network.`,
      ),
    ).toBeVisible();
  });

  it("Use a different account signs Claude Code in for Atlas alone, and the chats run on it", async () => {
    const fake = new FakeSelfHosting();
    const { user, section, engine } = await openModel(new FakeEngine(), { selfHosting: fake });
    const claude = within(await section.findByRole("form", { name: "Your Claude subscription" }));
    expect(
      claude.getAllByRole("listitem").map((row) => row.querySelector("b")?.textContent),
    ).toEqual(["Use my Claude subscription", "An account for Atlas alone", "Sign-in token"]);
    expect(
      claude.getByText(
        "Sign in to another Claude account just for Atlas. Claude Code in your terminal stays signed in as it is.",
      ),
    ).toBeVisible();

    await user.click(claude.getByRole("button", { name: "Use a different account" }));

    expect(await claude.findByText("Finish in the browser window that opened.")).toBeVisible();
    expect(fake.signIns).toEqual([["claude", "atlas"]]);
    engine.modelKey.claudeForAtlas = { email: "sam@example.com", plan: "Claude Pro" };
    await act(async () => fake.signInEnds("claude"));

    expect(
      await section.findByText(
        /Your chats and Atlas's work run on Claude Pro on sam@example\.com, through Claude Code on this Mac\./,
      ),
    ).toBeInTheDocument();
    expect(
      await claude.findByText(
        "Claude Pro on sam@example.com. Claude Code in your terminal stays signed in as it is.",
      ),
    ).toBeVisible();
    expect(fake.plans.claude).toBe("signed-in");

    await user.click(claude.getByRole("button", { name: "Use it" }));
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
    const { user, section, engine } = await openModel(new FakeEngine(), { selfHosting: fake });
    const chatgpt = within(await section.findByRole("form", { name: "Your ChatGPT subscription" }));

    await user.click(chatgpt.getByRole("button", { name: "Use a different account" }));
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
    const { user, section, engine } = await openModel(new FakeEngine(), { selfHosting: fake });
    const claude = within(await section.findByRole("form", { name: "Your Claude subscription" }));

    await user.click(claude.getByRole("button", { name: "Use a different account" }));
    await user.click(await claude.findByRole("button", { name: "Stop" }));

    expect(fake.cancelled).toEqual(["claude"]);
    expect(await claude.findByRole("button", { name: "Use a different account" })).toBeEnabled();
    expect(uses(engine)).toEqual([]);
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("offers no account for Atlas alone with Atlas on another computer", async () => {
    const { section } = await openModel(new FakeEngine(), {
      server: ELSEWHERE,
      selfHosting: new FakeSelfHosting(),
    });
    const claude = within(await section.findByRole("form", { name: "Your Claude subscription" }));

    expect(claude.queryByText("An account for Atlas alone")).toBeNull();
    expect(section.queryByRole("button", { name: "Use a different account" })).toBeNull();
  });

  it("runs the chats on the user's ChatGPT subscription once Codex is signed in", async () => {
    const { user, section, engine } = await openModel();
    const form = within(await section.findByRole("form", { name: "Your ChatGPT subscription" }));

    await user.click(form.getByRole("button", { name: "Use it" }));

    expect(await section.findByText("Your ChatGPT subscription")).toBeInTheDocument();
    expect(
      await section.findByText(
        /Your chats and Atlas's work run on ChatGPT Plus on dana@example\.com, through Codex/,
      ),
    ).toBeInTheDocument();
    expect(form.getByRole("button", { name: "Check again" })).toBeInTheDocument();
    const claude = within(section.getByRole("form", { name: "Your Claude subscription" }));
    expect(claude.getByRole("button", { name: "Use it" })).toBeInTheDocument();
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
      const { user, section } = await openModel(engine);
      const form = within(await section.findByRole("form", { name: "Your ChatGPT subscription" }));

      await user.click(form.getByRole("button", { name: "Use it" }));

      const alert = await form.findByRole("alert");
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
    const { user, section } = await openModel(engine);
    const form = within(await section.findByRole("form", { name: "Your ChatGPT subscription" }));

    await user.click(form.getByRole("button", { name: "Use it" }));

    expect(await section.findByText(/this computer has 0\.180\.1/)).toBeInTheDocument();
  });

  it("leaves one subscription for the other, and goes back to Atlas's AI on Stop using", async () => {
    const { user, section } = await openModel();
    const claude = within(await section.findByRole("form", { name: "Your Claude subscription" }));
    const chatgpt = within(section.getByRole("form", { name: "Your ChatGPT subscription" }));
    await user.click(claude.getByRole("button", { name: "Use it" }));
    await section.findByText("Your Claude subscription");

    await user.click(chatgpt.getByRole("button", { name: "Use it" }));

    expect(await section.findByText("Your ChatGPT subscription")).toBeInTheDocument();
    expect(section.queryByText("Your Claude subscription")).toBeNull();
    await user.click(section.getByRole("button", { name: "Stop using" }));
    await waitFor(() => expect(section.getByText("Atlas's AI")).toBeInTheDocument());
  });

  describe("my own model", () => {
    it("asks for the server's address, a model and a key only if it asks for one", async () => {
      const { user, section } = await openModel();
      const form = within(await section.findByRole("form", { name: "Your own key" }));

      await user.selectOptions(form.getByRole("combobox", { name: "Provider" }), "My own model");

      expect(
        form.getAllByRole("listitem").map((row) => row.querySelector("b")?.textContent),
      ).toEqual(["Provider", "Address", "Model", "Key"]);
      expect(form.getByRole("textbox", { name: "Address" })).toHaveAttribute(
        "placeholder",
        "http://localhost:11434",
      );
      expect(
        form.getByText(
          "Where your model server answers: Ollama, LM Studio, llama.cpp or vLLM, on this Mac or another on your network.",
        ),
      ).toBeVisible();
      expect(form.getByRole("combobox", { name: "Model" })).toHaveValue("qwen3:4b");
      expect(
        form.getByText("One your server has that can call tools. Atlas tries it before saving."),
      ).toBeVisible();
      expect(form.getByText("Only if your server asks for one.")).toBeVisible();
      expect(form.queryByText(/Make one at/)).toBeNull();
      expect(form.getByRole("button", { name: "Save" })).toBeDisabled();
    });

    it("saves with no key once the server answers, and says what Atlas can't do on the model", async () => {
      const engine = new FakeEngine();
      engine.modelKey.servers.set("http://localhost:11434", ["qwen3:4b", "qwen3:8b"]);
      engine.modelKey.serverNotes = [NO_PICTURES];
      const { user, section } = await openModel(engine);
      const form = within(await section.findByRole("form", { name: "Your own key" }));
      await user.selectOptions(form.getByRole("combobox", { name: "Provider" }), "My own model");

      await user.type(form.getByRole("textbox", { name: "Address" }), "http://localhost:11434");
      expect(form.getByRole("combobox", { name: "Model" })).toHaveValue("qwen3:4b");
      await user.click(form.getByRole("button", { name: "Save" }));

      const runsOn = within(section.getByRole("region", { name: "Runs on" }));
      expect(await runsOn.findByText("Your own model")).toBeInTheDocument();
      expect(runsOn.getByText(/qwen3:4b at http:\/\/localhost:11434\. Saved/)).toBeInTheDocument();
      expect(runsOn.getByText(NO_PICTURES)).toBeInTheDocument();
      expect(runsOn.getByRole("button", { name: "Remove" })).toBeInTheDocument();
      expect(await screen.findByText("Atlas now runs on your own model.")).toBeInTheDocument();
      expect(saves(engine)).toEqual([
        {
          provider: "model-server",
          model: "qwen3:4b",
          address: "http://localhost:11434",
          key: "",
        },
      ]);
    });

    it("keeps the server's key for another model at the same address, never for another", async () => {
      const engine = new FakeEngine();
      engine.modelKey.servers.set("http://localhost:11434", ["qwen3:4b", "qwen3:8b"]);
      engine.modelKey.servers.set("http://192.168.1.20:11434", ["qwen3:8b"]);
      const { user, section } = await openModel(engine);
      const form = within(await section.findByRole("form", { name: "Your own key" }));
      await user.selectOptions(form.getByRole("combobox", { name: "Provider" }), "My own model");
      await user.type(form.getByRole("textbox", { name: "Address" }), "http://localhost:11434");
      await user.type(form.getByLabelText("Key"), "vllm-token");
      await user.click(form.getByRole("button", { name: "Save" }));
      const runsOn = within(section.getByRole("region", { name: "Runs on" }));
      expect(await runsOn.findByText(/qwen3:4b at http:\/\/localhost:11434/)).toBeInTheDocument();

      await typeModel(user, form, "qwen3:8b");
      await user.click(form.getByRole("button", { name: "Save" }));
      expect(await runsOn.findByText(/qwen3:8b at http:\/\/localhost:11434/)).toBeInTheDocument();
      await user.clear(form.getByRole("textbox", { name: "Address" }));
      await user.type(form.getByRole("textbox", { name: "Address" }), "http://192.168.1.20:11434");
      await user.click(form.getByRole("button", { name: "Save" }));
      expect(await runsOn.findByText(/qwen3:8b at http:\/\/192\.168\.1\.20/)).toBeInTheDocument();

      expect(saves(engine).map((each) => each.key)).toEqual(["vllm-token", null, ""]);
    });

    it("says while it checks that a model without a graphics card can take minutes", async () => {
      const engine = new FakeEngine();
      const { user, section } = await openModel(engine);
      engine.handlers["model_key.save"] = () => undefined;
      const form = within(await section.findByRole("form", { name: "Your own key" }));
      await user.selectOptions(form.getByRole("combobox", { name: "Provider" }), "My own model");

      await user.type(form.getByRole("textbox", { name: "Address" }), "localhost:11434");
      await user.click(form.getByRole("button", { name: "Save" }));

      expect(
        await form.findByRole("button", { name: "Checking your model server…" }),
      ).toBeDisabled();
      expect(
        form.getByText(
          "A model on a computer without a graphics card can take a few minutes to answer.",
        ),
      ).toBeVisible();
    });

    it("says plainly when the server has no such model, the command set as code, and keeps nothing", async () => {
      const engine = new FakeEngine();
      engine.modelKey.servers.set("http://localhost:11434", ["llama3.1:8b"]);
      const { user, section } = await openModel(engine);
      const form = within(await section.findByRole("form", { name: "Your own key" }));
      await user.selectOptions(form.getByRole("combobox", { name: "Provider" }), "My own model");

      await user.type(form.getByRole("textbox", { name: "Address" }), "http://localhost:11434");
      await user.click(form.getByRole("button", { name: "Save" }));

      const alert = await form.findByRole("alert");
      expect(alert).toHaveTextContent(
        "Your model server has no model named qwen3:4b. It has llama3.1:8b.",
      );
      expect(alert.querySelector("code")?.textContent).toBe("ollama pull qwen3:4b");
      expect(engine.modelKey.saved).toBeNull();
      expect(section.getByText("Atlas's AI")).toBeInTheDocument();
    });

    it("says plainly when nothing answers at the address", async () => {
      const { user, section } = await openModel();
      const form = within(await section.findByRole("form", { name: "Your own key" }));
      await user.selectOptions(form.getByRole("combobox", { name: "Provider" }), "My own model");

      await user.type(form.getByRole("textbox", { name: "Address" }), "http://localhost:1234");
      await user.click(form.getByRole("button", { name: "Save" }));

      expect(await form.findByRole("alert")).toHaveTextContent(
        "Atlas couldn't reach a model server at http://localhost:1234. Check it's running, and that the address and port are the ones it prints.",
      );
      expect(section.getByText("Atlas's AI")).toBeInTheDocument();
    });

    it("sends no address with another provider's key", async () => {
      const engine = new FakeEngine();
      engine.modelKey.takes.add(CLAUDE_KEY);
      const { user, section } = await openModel(engine);
      const form = within(await section.findByRole("form", { name: "Your own key" }));
      await user.selectOptions(form.getByRole("combobox", { name: "Provider" }), "My own model");
      await user.type(form.getByRole("textbox", { name: "Address" }), "http://localhost:11434");

      await user.selectOptions(form.getByRole("combobox", { name: "Provider" }), "Anthropic");
      expect(form.queryByRole("textbox", { name: "Address" })).toBeNull();
      await pasteKey(user, form, "Anthropic", CLAUDE_KEY);
      await user.click(form.getByRole("button", { name: "Save" }));

      expect(await section.findByText(/Anthropic · claude-sonnet-5-5/)).toBeInTheDocument();
      expect(saves(engine)).toEqual([
        { provider: "anthropic", model: "claude-sonnet-5-5", key: CLAUDE_KEY },
      ]);
    });
  });

  it("shows recorded tokens and spend in Usage without developer mode", async () => {
    const engine = new FakeEngine();
    engine.handlers["cost.read"] = (_params, { answer }) =>
      answer({
        model_billed_usd: 0.1234,
        paid_tools_estimated_usd: 0,
        computer_estimated_usd: 0,
        reserved_or_uncertain_usd: 0,
        infrastructure_uncertain: true,
        pricing_configured: false,
        storage_month_estimated_usd: null,
        server_month_estimated_usd: null,
        input_tokens: 4200,
        cached_tokens: 1000,
        output_tokens: 800,
        reasoning_tokens: 250,
        research_usage: [],
      });
    const { section } = await openModel(engine);
    expect(
      await section.findByText("4,200 in · 1,000 cached · 800 out · 250 reasoning"),
    ).toBeVisible();
    expect(section.getByText("$0.1234")).toBeVisible();
  });

  it("offers one-click fill for detected local Ollama servers", async () => {
    const engine = new FakeEngine();
    engine.modelKey.localServers = [
      {
        name: "Ollama",
        address: "http://127.0.0.1:11434",
        models: ["qwen3:8b"],
        needs_key: false,
      },
    ];
    engine.modelKey.servers.set("http://127.0.0.1:11434", ["qwen3:8b"]);
    const { user, section } = await openModel(engine);
    const form = within(await section.findByRole("form", { name: "Your own key" }));
    await user.selectOptions(form.getByRole("combobox", { name: "Provider" }), "My own model");

    await user.click(await form.findByRole("button", { name: "Use Ollama (1)" }));
    expect(form.getByRole("textbox", { name: "Address" })).toHaveValue("http://127.0.0.1:11434");
    await user.click(form.getByRole("button", { name: "Save" }));
    expect(await section.findByText(/qwen3:8b at http:\/\/127\.0\.0\.1:11434/)).toBeInTheDocument();
  });

  it("keeps an active subscription when saving a companion key and configures a background model", async () => {
    const engine = new FakeEngine();
    engine.modelKey.takes.add(CLAUDE_KEY);
    engine.modelKey.servers.set("http://127.0.0.1:11434", ["qwen3:8b"]);
    engine.modelKey.localServers = [
      {
        name: "Ollama",
        address: "http://127.0.0.1:11434",
        models: ["qwen3:8b"],
        needs_key: false,
      },
    ];
    const { user, section } = await openModel(engine);
    const claude = within(await section.findByRole("form", { name: "Your Claude subscription" }));
    await user.click(claude.getByRole("button", { name: "Use it" }));
    await section.findByText("Your Claude subscription");

    const own = within(section.getByRole("form", { name: "Your own key" }));
    await user.selectOptions(own.getByRole("combobox", { name: "Provider" }), "Anthropic");
    await user.type(own.getByLabelText("Anthropic key"), CLAUDE_KEY);
    await user.click(own.getByRole("button", { name: "Keep subscription & save" }));

    expect(await section.findByText("Your Claude subscription")).toBeInTheDocument();
    expect(
      section.getByText(/Looking at pictures, coding jobs and reruns run on your Anthropic key/),
    ).toBeInTheDocument();

    const bgRegion = within(section.getByRole("region", { name: "Background work" }));
    await user.click(bgRegion.getByRole("button", { name: "Choose model" }));
    const bgForm = within(bgRegion.getByRole("form", { name: "Background work model" }));
    await user.selectOptions(
      bgForm.getByRole("combobox", { name: "Background provider" }),
      "My own model",
    );
    await user.click(await bgForm.findByRole("button", { name: "Use Ollama (1)" }));
    await user.click(bgForm.getByRole("button", { name: "Save background model" }));
    expect(await bgRegion.findByText("Your model server · qwen3:8b")).toBeInTheDocument();

    await user.click(bgRegion.getByRole("button", { name: "Remove" }));
    expect(await bgRegion.findByText("Same as your main model")).toBeInTheDocument();
  });
});
