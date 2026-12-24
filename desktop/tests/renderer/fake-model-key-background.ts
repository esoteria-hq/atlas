// Background-model save logic for FakeModelKey (split out to keep fake-model-key.ts concise).
import {
  type ModelKeySaveBackgroundParams,
  type ModelKeyView,
  type ModelProviderView,
  type ReasoningEffort,
  RPC_ERROR_CODES,
} from "../../src/contract/generated";

export interface BackgroundSaveContext {
  view: ModelKeyView;
  providers: readonly ModelProviderView[];
  servers: ReadonlyMap<string, string[]>;
  serverNotes: readonly string[];
  takes: ReadonlySet<string>;
  saved: string | null;
  now: number;
}

export type BackgroundSaveResult =
  { ok: true; view: ModelKeyView } | { ok: false; code: number; message: string };

export function saveBackgroundView(
  ctx: BackgroundSaveContext,
  params: ModelKeySaveBackgroundParams,
): BackgroundSaveResult {
  const { mode = "provider", subscription, provider, model, key = null, address, effort } = params;
  const cleanEffort: ReasoningEffort = effort ?? "medium";
  if (mode === "inherit") {
    return {
      ok: true,
      view: {
        ...ctx.view,
        background: { mode: "inherit", effort: cleanEffort, saved_at: ctx.now },
      },
    };
  }
  const cleanModel = (model ?? "").trim();
  if (!cleanModel)
    return { ok: false, code: RPC_ERROR_CODES.INVALID_PARAMS, message: "Choose a model." };
  if (mode === "subscription") {
    const subName = subscription ?? ctx.view.subscription?.name ?? null;
    if (!ctx.view.subscription || !subName || ctx.view.subscription.name !== subName)
      return {
        ok: false,
        code: RPC_ERROR_CODES.INVALID_PARAMS,
        message: "Connect a Claude or ChatGPT subscription first.",
      };
    return {
      ok: true,
      view: {
        ...ctx.view,
        background: {
          mode: "subscription",
          subscription: subName,
          model: cleanModel,
          saved_at: ctx.now,
          effort: cleanEffort,
        },
      },
    };
  }
  if (!provider)
    return {
      ok: false,
      code: RPC_ERROR_CODES.INVALID_PARAMS,
      message: "Choose a provider for background tasks.",
    };
  const shown = ctx.providers.find((each) => each.name === provider)?.shown ?? provider;
  if (provider === "model-server") {
    const typed = address ?? "";
    const has = ctx.servers.get(typed);
    if (!has)
      return {
        ok: false,
        code: RPC_ERROR_CODES.UNAVAILABLE,
        message: `Atlas couldn't reach a model server at ${typed}.`,
      };
    if (!has.includes(cleanModel))
      return {
        ok: false,
        code: RPC_ERROR_CODES.INVALID_PARAMS,
        message: `Your model server has no model named ${cleanModel}.`,
      };
    return {
      ok: true,
      view: {
        ...ctx.view,
        background: {
          mode: "provider",
          provider,
          model: cleanModel,
          saved_at: ctx.now,
          refused: null,
          address: `${typed}/v1`,
          notes: [...ctx.serverNotes],
          effort: cleanEffort,
        },
      },
    };
  }
  const effectiveKey = key ?? (ctx.view.provider === provider ? ctx.saved : null) ?? "";
  if (!ctx.takes.has(effectiveKey))
    return {
      ok: false,
      code: RPC_ERROR_CODES.INVALID_PARAMS,
      message: `${shown} refused that key.`,
    };
  return {
    ok: true,
    view: {
      ...ctx.view,
      background: {
        mode: "provider",
        provider,
        model: cleanModel,
        saved_at: ctx.now,
        refused: null,
        address: null,
        notes: [],
        effort: cleanEffort,
      },
    },
  };
}
