// The website's card box (window.atlas.account.cardBox): the gateway's SetupIntent, Stripe's
// script loaded only now and only here, its Payment Element mounted on Atlas's page, and the
// finished SetupIntent handed back to the gateway, which makes its card the Plan's
// (docs/adr/2026-10-21-the-card-box-is-stripes-own-frame.md). The card number stays in Stripe's
// frame; this page never reads it.
import type { CardBox, CardHost } from "../src/preload/bridge";
import { isRecord } from "../src/shared/narrow";

const STRIPE_JS = "https://js.stripe.com/v3/";
const COULDNT_OPEN = "Atlas couldn't open the card box. Try again.";
const COULDNT_SAVE = "Atlas couldn't save your card. Try again.";

/** The few calls of Stripe.js the box makes. */
interface StripeJs {
  elements(options: { clientSecret: string; appearance: object }): {
    create(kind: "payment", options: object): { mount(host: HTMLElement): void; destroy(): void };
  };
  confirmSetup(options: {
    elements: unknown;
    redirect: "if_required";
  }): Promise<{ error?: { message?: string }; setupIntent?: { id: string } }>;
}
type StripeFactory = (publishableKey: string) => StripeJs;

declare global {
  interface Window {
    /** Stripe.js's own global, once its script has loaded. */
    Stripe?: StripeFactory;
  }
}

/** Stripe's box mounted in `host`, or why not, in words for the rep. */
export async function openCardBox(host: CardHost): Promise<CardBox | string> {
  if (!(host instanceof HTMLElement)) return COULDNT_OPEN;
  const answer = await post("/account/billing/card/start", {}, COULDNT_OPEN);
  if (typeof answer === "string") return answer;
  const { client_secret, publishable_key } = answer;
  if (typeof client_secret !== "string" || typeof publishable_key !== "string") return COULDNT_OPEN;
  const Stripe = await stripeJs();
  if (!Stripe) return COULDNT_OPEN;
  const stripe = Stripe(publishable_key);
  const elements = stripe.elements({ clientSecret: client_secret, appearance: APPEARANCE });
  const element = elements.create("payment", { layout: "tabs" });
  element.mount(host);
  return {
    save: async () => {
      const done = await stripe.confirmSetup({ elements, redirect: "if_required" });
      if (done.error || !done.setupIntent) return done.error?.message ?? COULDNT_SAVE;
      const saved = await post(
        "/account/billing/card",
        { setup_intent: done.setupIntent.id },
        COULDNT_SAVE,
      );
      return typeof saved === "string" ? saved : null;
    },
    close: () => element.destroy(),
  };
}

/** Atlas's ink and paper in Stripe's frame. */
const APPEARANCE = {
  theme: "stripe",
  variables: {
    colorPrimary: "#121117",
    colorText: "#121117",
    colorDanger: "#b4361f",
    borderRadius: "10px",
    fontFamily: "-apple-system, BlinkMacSystemFont, 'Segoe UI', system-ui, sans-serif",
  },
};

async function post(
  path: string,
  body: object,
  failed: string,
): Promise<Record<string, unknown> | string> {
  const answer = await fetch(path, {
    method: "POST",
    credentials: "same-origin",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  }).catch(() => null);
  const read: unknown = await answer?.json().catch(() => null);
  if (answer?.ok && isRecord(read)) return read;
  return isRecord(read) && typeof read["error"] === "string" ? read["error"] : failed;
}

/** Stripe.js, loaded once on first use. */
function stripeJs(): Promise<StripeFactory | null> {
  const loaded = window.Stripe;
  if (loaded) return Promise.resolve(loaded);
  return new Promise((resolve) => {
    const script = document.createElement("script");
    script.src = STRIPE_JS;
    script.onload = () => resolve(window.Stripe ?? null);
    script.onerror = () => resolve(null);
    document.head.append(script);
  });
}
