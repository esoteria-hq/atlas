// Subscription waterfall helpers for FakeModelKey (keeps fake-model-key.ts under the file cap).
import {
  type ModelKeyView,
  RPC_ERROR_CODES,
  type SignIn,
  type SubscriptionName,
} from "../../src/contract/generated";

export type WaterfallMutationResult =
  { ok: true; view: ModelKeyView } | { ok: false; refuse: { code: number; message: string } };

export function saveBackupView(
  view: ModelKeyView,
  opts: {
    name: SubscriptionName;
    from: SignIn;
    model: string | null;
    codexNote: string | null;
    now: number;
  },
): WaterfallMutationResult {
  if (!view.subscription || view.subscription.name === opts.name) {
    return {
      ok: false,
      refuse: {
        code: RPC_ERROR_CODES.INVALID_PARAMS,
        message: "Choose the other subscription as your backup.",
      },
    };
  }
  return {
    ok: true,
    view: {
      ...view,
      waterfall: {
        at_limit: "switch",
        ...view.waterfall,
        backup: {
          name: opts.name,
          since: opts.now,
          sign_in: opts.from,
          in_config: false,
          note: opts.name === "chatgpt" ? opts.codexNote : null,
          model: opts.model,
        },
      },
    },
  };
}

export function swapSubscriptionsView(view: ModelKeyView, now: number): WaterfallMutationResult {
  const primary = view.subscription;
  const backup = view.waterfall?.backup ?? null;
  if (!primary || !backup) {
    return {
      ok: false,
      refuse: {
        code: RPC_ERROR_CODES.INVALID_PARAMS,
        message: "Connect both Claude and ChatGPT subscriptions before swapping them.",
      },
    };
  }
  return {
    ok: true,
    view: {
      ...view,
      use: backup.name === "claude" ? "claude-subscription" : "chatgpt-subscription",
      subscription: { ...backup, since: now },
      waterfall: { at_limit: "switch", ...view.waterfall, backup: primary },
    },
  };
}

export function approvePaidFallbackView(view: ModelKeyView, now: number): WaterfallMutationResult {
  if (!view.provider || !view.model || view.refused) {
    return {
      ok: false,
      refuse: {
        code: RPC_ERROR_CODES.INVALID_PARAMS,
        message: "Save a working API key in Settings › Models before using paid fallback.",
      },
    };
  }
  return {
    ok: true,
    view: {
      ...view,
      waterfall: {
        at_limit: "switch",
        ...view.waterfall,
        paid_fallback: {
          approved_until: now + 1800,
          provider: view.provider,
          model: view.model,
        },
      },
    },
  };
}

export function leaveTargetedView(
  view: ModelKeyView,
  target: SubscriptionName | null,
): ModelKeyView | null {
  const backup = view.waterfall?.backup ?? null;
  if (target && backup && backup.name === target) {
    return { ...view, waterfall: { at_limit: "switch", ...view.waterfall, backup: null } };
  }
  if (target && view.subscription?.name === target && backup) {
    return {
      ...view,
      use: backup.name === "claude" ? "claude-subscription" : "chatgpt-subscription",
      subscription: backup,
      waterfall: { at_limit: "switch", ...view.waterfall, backup: null },
    };
  }
  return null;
}
