// The fake engine's Settings › Language, as atlas/api/model_key_handlers.py carries it out: a key
// in `takes` is kept (the key itself only in `saved`, as the engine seals it), any other is refused
// the provider's name; a save with no key keeps the one saved for the same provider (a model
// server's only at the same address), or is refused; Remove goes back to Atlas's key, or to waiting
// for one on the own-key plan. Test answers for the key typed, else the one saved, as the provider
// would, keeping nothing.
// The Claude subscription is chosen once the user's Claude Code (`claude`) is found signed in, or a
// token in `takesTokens` is pasted (kept only in `token`); the ChatGPT subscription once their
// Codex (`codex`) is found signed in with ChatGPT, named when it isn't the version Atlas was proven
// with (`codexNote`). Choosing one leaves the other; saving a key or leaving switches back. Each
// program says the account it is signed in to (`claudeAccount`, `codexAccount`; a pasted token
// names none), and the account it keeps for Atlas alone, once the user signed one in there
// (`claudeForAtlas`, `codexForAtlas`); a subscription chosen on that one says so (`sign_in`). The
// user's own model server is kept once one of `servers` answers at its address with the model, its
// `/v1` address and `serverNotes` beside it; any other is refused in the engine's words. A
// provider's models are listed from `lists` for a key it takes, typed or saved, and a server's from
// what it has; otherwise Atlas's suggestions. A model in `missing` is refused at Save, as the
// engine's try refuses one the provider doesn't have.
import {
  type LocalModelServerView,
  type ModelChoiceView,
  type ModelKeyUsageView,
  type ModelKeyView,
  type ModelListView,
  type ModelPlan,
  type ModelProviderName,
  type ModelProviderView,
  type PlanAccountView,
  type ReasoningEffort,
  RPC_ERROR_CODES,
  type SignIn,
  type SubscriptionName,
} from "../../src/contract/generated";
import type { FakeEngine } from "./fake-engine";
import {
  approvePaidFallbackView,
  leaveTargetedView,
  saveBackupView,
  swapSubscriptionsView,
} from "./fake-model-key-waterfall";

type Handlers = FakeEngine["handlers"];
type Method =
  | "model_key.get"
  | "model_key.models"
  | "model_key.save"
  | "model_key.test"
  | "model_key.remove"
  | "model_key.save_background"
  | "model_key.remove_background"
  | "model_key.save_subagent"
  | "model_key.remove_subagent"
  | "model_key.use_subscription"
  | "model_key.leave_subscription"
  | "model_key.swap_subscriptions"
  | "model_key.approve_paid_fallback"
  | "model_key.revoke_paid_fallback"
  | "model_key.set_effort"
  | "model_key.programs"
  | "model_key.usage"
  | "model_key.set_at_limit"
  | "model_key.local_servers";

type ClaudeCode = "signed-in" | "signed-out" | "missing";
type Codex = "signed-in" | "signed-out" | "api-key" | "missing";

const NOT_INSTALLED =
  "Atlas can't find Claude Code on this computer. Install Claude Code, run `claude` once to sign in with your Claude plan, then try again.";
const NOT_SIGNED_IN =
  "Claude Code isn't signed in. Run `claude` once on this computer to sign in with your Claude plan, then try again. On a server, run `claude setup-token` and paste the token it gives below.";
const TOKEN_REFUSED =
  "Claude didn't take that token. Run `claude setup-token` again and paste the whole token it gives.";
const CODEX_WORDS: Record<Exclude<Codex, "signed-in">, string> = {
  missing:
    "Atlas can't find Codex on this computer. Install Codex (`curl -fsSL https://chatgpt.com/codex/install.sh | sh -s -- --release 0.172.0`), run `codex login` once to sign in with ChatGPT, then try again.",
  "signed-out":
    "Codex isn't signed in. Run `codex login` once on this computer and sign in with ChatGPT, then try again. On a server, run `codex login --device-auth`.",
  "api-key":
    "Codex here is signed in with an API key, not a ChatGPT plan. Run `codex logout`, then `codex login` and sign in with ChatGPT, then try again.",
};

const ATLAS_SIGNED_OUT: Record<SubscriptionName, string> = {
  claude:
    "The Claude account you signed in to for Atlas alone is signed out. In Settings › Language, choose Use a different account and sign in again.",
  chatgpt:
    "The ChatGPT account you signed in to for Atlas alone is signed out. In Settings › Language, choose Use a different account and sign in again.",
};

const NOW = 1_791_550_000;

const PROVIDERS: ModelProviderView[] = [
  {
    name: "openai",
    shown: "OpenAI",
    models: ["gpt-6-luna", "gpt-5.6-luna"],
    keys_page: "https://platform.openai.com/api-keys",
    free_tier: null,
  },
  {
    name: "anthropic",
    shown: "Anthropic",
    models: ["claude-sonnet-5-5", "claude-opus-5-5", "claude-haiku-5-5"],
    keys_page: "https://platform.claude.com/settings/keys",
    free_tier: null,
  },
  {
    name: "openrouter",
    shown: "OpenRouter",
    models: ["anthropic/claude-sonnet-5.5", "anthropic/claude-opus-5.5"],
    keys_page: "https://openrouter.ai/settings/keys",
    free_tier: null,
  },
  {
    name: "deepseek",
    shown: "DeepSeek",
    models: ["deepseek-flash", "deepseek-v4-pro"],
    keys_page: "https://platform.deepseek.com/api_keys",
    free_tier: null,
  },
  {
    name: "kimi",
    shown: "Kimi",
    models: ["kimi-k3.1-pro", "kimi-k3.1-pro-highspeed", "kimi-k3"],
    keys_page: "https://platform.kimi.ai/console/api-keys",
    free_tier: null,
  },
  {
    name: "gemini",
    shown: "Gemini",
    models: ["gemini-3.5-flash-lite", "gemini-3.8-flash", "gemini-4-hydrogen"],
    keys_page: "https://aistudio.google.com/apikey",
    free_tier:
      "Free up to Google's limits on calls a minute and a day. On the free tier, Google may use what Atlas sends to improve its products.",
  },
  {
    name: "model-server",
    shown: "Your model server",
    models: ["qwen3:4b", "ministral-3:3b", "llama3.1:8b"],
    keys_page: null,
    free_tier: null,
  },
];

const AND = new Intl.ListFormat("en-GB", { type: "conjunction" });
const CLAUDE_ALIASES = new Set(["haiku", "sonnet", "opus"]);
const OPENAI_PREFIXES = ["gpt-", "o1", "o3", "o4", "codex"];

export class FakeModelKey {
  /** The keys the providers take. */
  readonly takes = new Set<string>();
  /** The key kept, as the engine seals it (empty for a model server that asks none); null when none is. */
  saved: string | null = null;
  /** The sealed key kept for a provider-mode subagent model; null when none is. */
  subagentSaved: string | null = null;
  plan: ModelPlan | null = null;
  /** What the check finds of the user's own Claude Code. */
  claude: ClaudeCode = "signed-in";
  /** The tokens from `claude setup-token` Claude takes. */
  readonly takesTokens = new Set<string>();
  /** The sign-in token kept, as the engine seals it; null when none is. */
  token: string | null = null;
  /** What the check finds of the user's own Codex. */
  codex: Codex = "signed-in";
  /** The accounts Claude Code and Codex are signed in to, as each says. */
  claudeAccount: PlanAccountView = { email: "dana@example.com", plan: "Claude Max 20x" };
  codexAccount: PlanAccountView = { email: "dana@example.com", plan: "ChatGPT Plus" };
  /** The account each keeps for Atlas alone; null until the user signs one in there. */
  claudeForAtlas: PlanAccountView | null = null;
  codexForAtlas: PlanAccountView | null = null;
  /** Where the chosen subscription signs in from. */
  signIn: SignIn = "program";
  /** What Settings says of the user's Codex when it isn't the version Atlas was proven with. */
  codexNote: string | null = null;
  /** Atlas's key file holds a model key: with no gateway naming a plan, Atlas's AI runs on it. */
  keyFile = true;
  /** The model servers the user runs, by the address they type: the models each has. */
  readonly servers = new Map<string, string[]>();
  /** What the engine says beside a saved model server: what Atlas can't do on the model. */
  serverNotes: string[] = [];
  /** Each provider's own list of the models its keys can run. */
  readonly lists = new Map<ModelProviderName, ModelListView>();
  /** Public model catalogs returned without a key (e.g. OpenRouter). */
  readonly publicLists = new Map<ModelProviderName, ModelListView>();
  /** Live model choices returned for Claude and ChatGPT subscriptions. */
  claudeChoices: ModelChoiceView[] | null = null;
  codexChoices: ModelChoiceView[] | null = null;
  /** Optional CLI version and update metadata returned by `model_key.programs`. */
  claudeVersion: string | null = null;
  claudeLatestVersion: string | null = null;
  claudeUpdate: string | null = null;
  codexVersion: string | null = null;
  codexLatestVersion: string | null = null;
  codexUpdate: string | null = null;
  /** Recorded `refresh` flags from `model_key.programs` and `model_key.models`. */
  readonly programsRefreshes: boolean[] = [];
  readonly modelsRefreshes: { provider: ModelProviderName; refresh: boolean }[] = [];
  /** Models no provider has: Save's try refuses them. */
  readonly missing = new Set<string>();
  effort: ReasoningEffort = "high";
  view: ModelKeyView = this.atlasKey();

  private atlasKey(): ModelKeyView {
    const waits = this.plan === "own-key" || (this.plan === null && !this.keyFile);
    return {
      use: waits ? "needs-key" : "atlas-key",
      plan: this.plan,
      provider: null,
      model: null,
      saved_at: null,
      refused: null,
      address: null,
      notes: [],
      providers: PROVIDERS,
      subscription: null,
      background: { mode: "inherit", effort: "medium" },
      subagent: { mode: "inherit", effort: "medium" },
      effort: this.effort,
      recipients: waits ? [] : recipientsOf("openai"),
    };
  }

  /** The Plan the gateway named: on the own-key plan with no key, Atlas waits for one. */
  onPlan(plan: ModelPlan): void {
    this.plan = plan;
    this.view = this.saved !== null ? { ...this.view, plan } : this.atlasKey();
  }

  /** No gateway and no model key in Atlas's key file: Atlas waits for the user's key or plan. */
  noKeyFile(): void {
    this.keyFile = false;
    this.view = this.saved !== null ? this.view : this.atlasKey();
  }

  // What `model_key.usage` answers, and the `programs` each ask named.
  usage: ModelKeyUsageView = { plans: [], key: null };
  readonly usageAsked: string[][] = [];

  /** Local model servers reported by `model_key.local_servers`. */
  localServers: LocalModelServerView[] = [];

  readonly handlers: Pick<Handlers, Method> = {
    "model_key.get": (_params, { answer }) => answer(structuredClone(this.view)),
    "model_key.usage": ({ programs }, { answer }) => {
      this.usageAsked.push([...(programs ?? [])]);
      answer(structuredClone(this.usage));
    },
    "model_key.models": ({ provider, key, address, refresh }, { answer }) => {
      this.modelsRefreshes.push({ provider, refresh: Boolean(refresh) });
      const chosen = PROVIDERS.find((each) => each.name === provider);
      const suggested: ModelListView = {
        models: (chosen?.models ?? []).map((name, index) => ({
          name,
          shown: null,
          recommended: index === 0,
        })),
        listed: false,
      };
      if (provider === "model-server") {
        const has = this.servers.get(address ?? "");
        return answer(
          has
            ? {
                models: has.map((name) => ({
                  name,
                  shown: null,
                  recommended: name === "qwen3:4b",
                })),
                listed: true,
              }
            : suggested,
        );
      }
      const usable = key
        ? this.takes.has(key)
        : this.saved !== null && this.view.provider === provider;
      answer(
        structuredClone(
          (usable && this.lists.get(provider)) || this.publicLists.get(provider) || suggested,
        ),
      );
    },
    "model_key.save": (
      { provider, model, key = "", address, keep_subscription = false },
      { answer, refuse },
    ) => {
      const shown = PROVIDERS.find((each) => each.name === provider)?.shown ?? provider;
      let sent = key;
      if (sent === null) {
        const sameServer = provider !== "model-server" || this.view.address === `${address}/v1`;
        if (this.saved === null || this.view.provider !== provider || !sameServer)
          return refuse({
            code: RPC_ERROR_CODES.INVALID_PARAMS,
            message:
              provider === "model-server"
                ? "Type the key again for this address. Atlas sends a saved key only to the address it was saved for."
                : `Paste your ${shown} key.`,
          });
        sent = this.saved;
      }
      let kept: Pick<ModelKeyView, "address" | "notes"> = { address: null, notes: [] };
      if (provider === "model-server") {
        const typed = address ?? "";
        const has = this.servers.get(typed);
        if (!has)
          return refuse({
            code: RPC_ERROR_CODES.UNAVAILABLE,
            message: `Atlas couldn't reach a model server at ${typed}. Check it's running, and that the address and port are the ones it prints.`,
          });
        if (!has.includes(model))
          return refuse({
            code: RPC_ERROR_CODES.INVALID_PARAMS,
            message: `Your model server has no model named ${model}. It has ${AND.format(has)}. Download it with \`ollama pull ${model}\`.`,
          });
        kept = { address: `${typed}/v1`, notes: [...this.serverNotes] };
      } else if (address !== undefined && address !== null)
        return refuse({
          code: RPC_ERROR_CODES.INVALID_PARAMS,
          message: `${shown} takes no address: Atlas knows where it is.`,
        });
      else if (!this.takes.has(sent))
        return refuse({
          code: RPC_ERROR_CODES.INVALID_PARAMS,
          message: `${shown} refused that key. Check you copied all of it, or make a new one.`,
        });
      else if (this.missing.has(model))
        return refuse({
          code: RPC_ERROR_CODES.INVALID_PARAMS,
          message: `${shown} has no model named ${model} for your key. Choose one from the list, or check the name.`,
        });
      this.saved = sent;
      if (!keep_subscription) {
        this.token = null;
        this.signIn = "program";
      }
      this.view = {
        ...this.view,
        use: keep_subscription && this.view.subscription ? this.view.use : "own-key",
        plan: this.plan,
        provider,
        model,
        saved_at: NOW,
        refused: null,
        ...kept,
        providers: PROVIDERS,
        subscription: keep_subscription ? this.view.subscription : null,
        background:
          !keep_subscription && this.view.background?.mode === "subscription"
            ? { mode: "inherit", effort: "medium" }
            : (this.view.background ?? { mode: "inherit", effort: "medium" }),
        subagent:
          !keep_subscription && this.view.subagent?.mode === "subscription"
            ? { mode: "inherit", effort: "medium" }
            : (this.view.subagent ?? { mode: "inherit", effort: "medium" }),
        recipients:
          keep_subscription && this.view.subscription
            ? this.view.recipients
            : recipientsOf(provider),
      };
      answer(structuredClone(this.view));
    },
    "model_key.save_background": (
      { mode = "provider", subscription, provider, model, key = null, address, effort },
      { answer, refuse },
    ) => {
      const cleanEffort: ReasoningEffort = effort ?? "medium";
      if (mode === "inherit") {
        this.view = {
          ...this.view,
          background: { mode: "inherit", effort: cleanEffort, saved_at: NOW },
        };
        return answer(structuredClone(this.view));
      }
      const cleanModel = (model ?? "").trim();
      if (!cleanModel)
        return refuse({ code: RPC_ERROR_CODES.INVALID_PARAMS, message: "Choose a model." });
      if (mode === "subscription") {
        const subName = subscription ?? this.view.subscription?.name ?? null;
        if (!this.view.subscription || !subName || this.view.subscription.name !== subName)
          return refuse({
            code: RPC_ERROR_CODES.INVALID_PARAMS,
            message: "Connect a Claude or ChatGPT subscription first.",
          });
        this.view = {
          ...this.view,
          background: {
            mode: "subscription",
            subscription: subName,
            model: cleanModel,
            saved_at: NOW,
            effort: cleanEffort,
          },
        };
        return answer(structuredClone(this.view));
      }
      if (!provider)
        return refuse({
          code: RPC_ERROR_CODES.INVALID_PARAMS,
          message: "Choose a provider for background tasks.",
        });
      const shown = PROVIDERS.find((each) => each.name === provider)?.shown ?? provider;
      if (provider === "model-server") {
        const typed = address ?? "";
        const has = this.servers.get(typed);
        if (!has)
          return refuse({
            code: RPC_ERROR_CODES.UNAVAILABLE,
            message: `Atlas couldn't reach a model server at ${typed}.`,
          });
        if (!has.includes(cleanModel))
          return refuse({
            code: RPC_ERROR_CODES.INVALID_PARAMS,
            message: `Your model server has no model named ${cleanModel}.`,
          });
        this.view = {
          ...this.view,
          background: {
            mode: "provider",
            provider,
            model: cleanModel,
            saved_at: NOW,
            refused: null,
            address: `${typed}/v1`,
            notes: [...this.serverNotes],
            effort: cleanEffort,
          },
        };
        return answer(structuredClone(this.view));
      }
      const effectiveKey = key ?? (this.view.provider === provider ? this.saved : null) ?? "";
      if (!this.takes.has(effectiveKey))
        return refuse({
          code: RPC_ERROR_CODES.INVALID_PARAMS,
          message: `${shown} refused that key.`,
        });
      this.view = {
        ...this.view,
        background: {
          mode: "provider",
          provider,
          model: cleanModel,
          saved_at: NOW,
          refused: null,
          address: null,
          notes: [],
          effort: cleanEffort,
        },
      };
      answer(structuredClone(this.view));
    },
    "model_key.remove_background": (_, { answer }) => {
      this.view = { ...this.view, background: { mode: "inherit", effort: "medium" } };
      answer(structuredClone(this.view));
    },
    "model_key.save_subagent": (
      { mode, subscription, provider, model, key = null, address, effort },
      { answer, refuse },
    ) => {
      const cleanModel = model.trim();
      if (!cleanModel)
        return refuse({ code: RPC_ERROR_CODES.INVALID_PARAMS, message: "Choose a model." });
      const cleanEffort: ReasoningEffort = effort ?? "medium";
      if (mode === "subscription") {
        const subName = subscription ?? this.view.subscription?.name ?? null;
        if (!this.view.subscription || !subName || this.view.subscription.name !== subName)
          return refuse({
            code: RPC_ERROR_CODES.INVALID_PARAMS,
            message: "Connect a Claude or ChatGPT subscription first.",
          });
        const lowered = cleanModel.toLowerCase();
        if (subName === "claude") {
          const claudeModels = PROVIDERS.find((each) => each.name === "anthropic")?.models ?? [];
          if (
            !lowered.startsWith("claude-") &&
            !CLAUDE_ALIASES.has(lowered) &&
            !claudeModels.includes(cleanModel)
          )
            return refuse({
              code: RPC_ERROR_CODES.INVALID_PARAMS,
              message:
                "Your Claude subscription only runs Claude models (such as claude-haiku-5-5 or claude-sonnet-5-5). Choose an API provider or local server to run another model.",
            });
        } else {
          const openaiModels = PROVIDERS.find((each) => each.name === "openai")?.models ?? [];
          if (
            !OPENAI_PREFIXES.some((prefix) => lowered.startsWith(prefix)) &&
            !openaiModels.includes(cleanModel)
          )
            return refuse({
              code: RPC_ERROR_CODES.INVALID_PARAMS,
              message:
                "Your ChatGPT subscription only runs ChatGPT and Codex models (such as gpt-6.2-sol or gpt-5.6-luna). Choose an API provider or local server to run another model.",
            });
        }
        this.subagentSaved = null;
        this.view = {
          ...this.view,
          subagent: {
            mode: "subscription",
            subscription: subName,
            model: cleanModel,
            saved_at: NOW,
            effort: cleanEffort,
          },
        };
        return answer(structuredClone(this.view));
      }
      if (!provider)
        return refuse({ code: RPC_ERROR_CODES.INVALID_PARAMS, message: "Choose a provider." });
      const shown = PROVIDERS.find((each) => each.name === provider)?.shown ?? provider;
      let sent = key;
      if (sent === null) {
        const currentSub = this.view.subagent;
        const fromSub =
          currentSub?.mode === "provider" &&
          currentSub.provider === provider &&
          this.subagentSaved !== null &&
          (provider !== "model-server" || currentSub.address === `${address}/v1`)
            ? this.subagentSaved
            : null;
        const fromPrimary =
          this.saved !== null &&
          this.view.provider === provider &&
          (provider !== "model-server" || this.view.address === `${address}/v1`)
            ? this.saved
            : null;
        const reused = fromSub ?? fromPrimary;
        if (reused === null)
          return refuse({
            code: RPC_ERROR_CODES.INVALID_PARAMS,
            message:
              provider === "model-server"
                ? "Type the key again for this address. Atlas sends a saved key only to the address it was saved for."
                : `Paste your ${shown} key.`,
          });
        sent = reused;
      }
      if (provider === "model-server") {
        const typed = address ?? "";
        const has = this.servers.get(typed);
        if (!has)
          return refuse({
            code: RPC_ERROR_CODES.UNAVAILABLE,
            message: `Atlas couldn't reach a model server at ${typed}. Check it's running, and that the address and port are the ones it prints.`,
          });
        if (!has.includes(cleanModel))
          return refuse({
            code: RPC_ERROR_CODES.INVALID_PARAMS,
            message: `Your model server has no model named ${cleanModel}. It has ${AND.format(has)}. Download it with \`ollama pull ${cleanModel}\`.`,
          });
        this.subagentSaved = sent;
        this.view = {
          ...this.view,
          subagent: {
            mode: "provider",
            provider,
            model: cleanModel,
            saved_at: NOW,
            refused: null,
            address: `${typed}/v1`,
            notes: [...this.serverNotes],
            effort: cleanEffort,
          },
        };
        return answer(structuredClone(this.view));
      }
      if (address !== undefined && address !== null)
        return refuse({
          code: RPC_ERROR_CODES.INVALID_PARAMS,
          message: `${shown} takes no address: Atlas knows where it is.`,
        });
      if (!this.takes.has(sent))
        return refuse({
          code: RPC_ERROR_CODES.INVALID_PARAMS,
          message: `${shown} refused that key. Check you copied all of it, or make a new one.`,
        });
      if (this.missing.has(cleanModel))
        return refuse({
          code: RPC_ERROR_CODES.INVALID_PARAMS,
          message: `${shown} has no model named ${cleanModel} for your key. Choose one from the list, or check the name.`,
        });
      this.subagentSaved = sent;
      this.view = {
        ...this.view,
        subagent: {
          mode: "provider",
          provider,
          model: cleanModel,
          saved_at: NOW,
          refused: null,
          address: null,
          notes: [],
          effort: cleanEffort,
        },
      };
      answer(structuredClone(this.view));
    },
    "model_key.remove_subagent": (_, { answer }) => {
      this.subagentSaved = null;
      this.view = { ...this.view, subagent: { mode: "inherit", effort: "medium" } };
      answer(structuredClone(this.view));
    },
    "model_key.test": ({ provider, key }, { answer }) => {
      if (provider === "model-server")
        return answer(
          this.view.provider === "model-server"
            ? { works: true, said: `Your model server answered with ${this.view.model}.` }
            : { works: false, said: "Set up your model server first: its address and a model." },
        );
      const shown = PROVIDERS.find((each) => each.name === provider)?.shown ?? provider;
      const sent = key ?? (this.view.provider === provider ? this.saved : null);
      if (sent === null)
        return answer({ works: false, said: `Paste your ${shown} key to test it.` });
      answer(
        this.takes.has(sent)
          ? { works: true, said: `${shown} took your key.` }
          : {
              works: false,
              said: `${shown} refused that key. Check you copied all of it, or make a new one.`,
            },
      );
    },
    "model_key.remove": (_params, { answer }) => {
      this.saved = null;
      const on = this.view.subscription?.name;
      const background = this.view.background ?? {
        mode: "inherit" as const,
        effort: "medium" as const,
      };
      const subagent = this.view.subagent ?? {
        mode: "inherit" as const,
        effort: "medium" as const,
      };
      this.view = { ...this.atlasKey(), background, subagent, ...(on && this.onSubscription(on)) };
      answer(structuredClone(this.view));
    },
    "model_key.use_subscription": (
      { name, token, sign_in, model, role = "primary" },
      { answer, refuse },
    ) => {
      const kept = this.view.subscription?.name === name ? this.signIn : "program";
      const from: SignIn = token ? "token" : (sign_in ?? kept);
      const forAtlas = name === "claude" ? this.claudeForAtlas : this.codexForAtlas;
      const words =
        from === "atlas"
          ? forAtlas
            ? null
            : ATLAS_SIGNED_OUT[name]
          : name === "chatgpt"
            ? this.codexRefusal()
            : this.refusal(from === "token" ? (token ?? this.token) : null);
      if (words) return refuse({ code: RPC_ERROR_CODES.INVALID_PARAMS, message: words });
      if (role === "backup") {
        const res = saveBackupView(this.view, {
          name,
          from,
          model: model ?? null,
          codexNote: this.codexNote,
          now: NOW,
        });
        if (!res.ok) return refuse(res.refuse);
        this.view = res.view;
        return answer(structuredClone(this.view));
      }
      this.token = name === "claude" && from === "token" ? (token ?? this.token) : null;
      this.signIn = from;
      const keptBackground =
        this.view.background?.mode === "subscription" && this.view.background.subscription !== name
          ? { mode: "inherit" as const, effort: "medium" as const }
          : (this.view.background ?? { mode: "inherit" as const, effort: "medium" as const });
      const keptSubagent =
        this.view.subagent?.mode === "subscription" && this.view.subagent.subscription !== name
          ? { mode: "inherit" as const, effort: "medium" as const }
          : (this.view.subagent ?? { mode: "inherit" as const, effort: "medium" as const });
      this.view = {
        ...this.view,
        ...this.onSubscription(name, model ?? null),
        waterfall: {
          at_limit: "switch",
          ...this.view.waterfall,
          backup:
            this.view.waterfall?.backup?.name === name
              ? null
              : (this.view.waterfall?.backup ?? null),
        },
        background: keptBackground,
        subagent: keptSubagent,
      };
      answer(structuredClone(this.view));
    },
    "model_key.swap_subscriptions": (_params, { answer, refuse }) => {
      const res = swapSubscriptionsView(this.view, NOW);
      if (!res.ok) return refuse(res.refuse);
      this.view = res.view;
      answer(structuredClone(this.view));
    },
    "model_key.approve_paid_fallback": (_params, { answer, refuse }) => {
      const res = approvePaidFallbackView(this.view, NOW);
      if (!res.ok) return refuse(res.refuse);
      this.view = res.view;
      answer(structuredClone(this.view));
    },
    "model_key.revoke_paid_fallback": (_params, { answer }) => {
      this.view = {
        ...this.view,
        waterfall: { at_limit: "switch", ...this.view.waterfall, paid_fallback: null },
      };
      answer(structuredClone(this.view));
    },
    "model_key.programs": (params, { answer }) => {
      this.programsRefreshes.push(Boolean(params?.refresh));
      const claudeFallback = ["claude-sonnet-5-5", "claude-opus-5-5", "claude-haiku-5-5"];
      const codexFallback = ["gpt-6.2-sol", "gpt-6-luna", "gpt-5.6-luna"];
      const claudeChoices: ModelChoiceView[] =
        this.claudeChoices ??
        claudeFallback.map((name, index) => ({
          name,
          shown: null,
          recommended: index === 0,
          efforts: null,
        }));
      const codexChoices: ModelChoiceView[] =
        this.codexChoices ??
        codexFallback.map((name, index) => ({
          name,
          shown: null,
          recommended: index === 0,
          efforts: null,
        }));
      answer({
        claude: {
          state: this.claude,
          account:
            this.claude !== "signed-in"
              ? null
              : this.view.subscription?.name === "claude" && this.signIn === "token"
                ? { email: null, plan: null }
                : this.claudeAccount,
          atlas: this.claudeForAtlas,
          install: "curl -fsSL https://claude.ai/install.sh | bash",
          sign_in: "claude setup-token",
          models: claudeChoices.map((choice) => choice.name),
          model_choices: structuredClone(claudeChoices),
          models_listed: this.claudeChoices !== null,
          version: this.claudeVersion,
          latest_version: this.claudeLatestVersion,
          update: this.claudeUpdate,
        },
        chatgpt: {
          state: this.codex === "api-key" ? "signed-out" : this.codex,
          account: this.codex === "signed-in" ? this.codexAccount : null,
          atlas: this.codexForAtlas,
          install: "curl -fsSL https://chatgpt.com/codex/install.sh | sh -s -- --release 0.172.0",
          sign_in: "codex login --device-auth",
          models: codexChoices.map((choice) => choice.name),
          model_choices: structuredClone(codexChoices),
          models_listed: this.codexChoices !== null,
          version: this.codexVersion,
          latest_version: this.codexLatestVersion,
          update: this.codexUpdate,
        },
      });
    },
    "model_key.local_servers": (_, { answer }) =>
      answer({ servers: structuredClone(this.localServers) }),
    "model_key.set_effort": ({ effort }, { answer }) => {
      this.effort = effort;
      this.view = { ...this.view, effort };
      answer(structuredClone(this.view));
    },
    "model_key.set_at_limit": ({ at_limit }, { answer }) =>
      answer((this.view = { ...this.view, waterfall: { ...this.view.waterfall, at_limit } })),
    "model_key.leave_subscription": (params, { answer }) => {
      const targeted = leaveTargetedView(this.view, params?.name ?? null);
      if (targeted) {
        this.view = targeted;
        return answer(structuredClone(this.view));
      }
      this.token = null;
      this.signIn = "program";
      const background =
        this.view.background?.mode === "subscription"
          ? { mode: "inherit" as const, effort: "medium" as const }
          : (this.view.background ?? { mode: "inherit" as const, effort: "medium" as const });
      const keptSubagent =
        this.view.subagent?.mode === "subscription"
          ? { mode: "inherit" as const, effort: "medium" as const }
          : (this.view.subagent ?? { mode: "inherit" as const, effort: "medium" as const });
      this.view =
        this.saved !== null
          ? {
              ...this.view,
              use: "own-key",
              subscription: null,
              waterfall: { at_limit: "switch" },
              background,
              subagent: keptSubagent,
              recipients: this.view.provider ? recipientsOf(this.view.provider) : [],
            }
          : { ...this.atlasKey(), background, subagent: keptSubagent };
      answer(structuredClone(this.view));
    },
  };

  private refusal(token: string | null): string | null {
    if (this.claude === "missing") return NOT_INSTALLED;
    if (token) return this.takesTokens.has(token) ? null : TOKEN_REFUSED;
    return this.claude === "signed-out" ? NOT_SIGNED_IN : null;
  }

  private codexRefusal(): string | null {
    return this.codex === "signed-in" ? null : CODEX_WORDS[this.codex];
  }

  private onSubscription(
    name: SubscriptionName,
    model: string | null = null,
  ): Pick<ModelKeyView, "use" | "subscription" | "recipients"> {
    return {
      use: name === "claude" ? "claude-subscription" : "chatgpt-subscription",
      recipients: recipientsOf(name === "claude" ? "anthropic" : "openai", name),
      subscription: {
        name,
        since: NOW,
        sign_in: this.signIn,
        in_config: false,
        note: name === "chatgpt" ? this.codexNote : null,
        model,
      },
    };
  }
}

const GOOGLE_DATA_BLOCKED = new Set<ModelProviderName>(["deepseek", "gemini", "kimi"]);
const OPT_OUT_URLS: Record<SubscriptionName, string> = {
  claude: "https://claude.ai/settings/data-privacy-controls",
  chatgpt: "https://chatgpt.com/#settings/DataControls",
};

/** The AI Atlas runs on alone, as an engine holding no other service's key names it. */
function recipientsOf(
  provider: ModelProviderName,
  subscription: SubscriptionName | null = null,
): ModelKeyView["recipients"] {
  const shown = PROVIDERS.find((each) => each.name === provider)?.shown;
  if (!shown) return [];
  const google_data = GOOGLE_DATA_BLOCKED.has(provider)
    ? "blocked"
    : subscription
      ? "confirm_opt_out"
      : "allowed";
  return [
    {
      name: provider,
      shown,
      gets: "Everything Atlas reads, to do the work",
      runs_atlas: true,
      google_data,
      opt_out_url: subscription ? OPT_OUT_URLS[subscription] : null,
    },
  ];
}
