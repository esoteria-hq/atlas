// Stripe's customer portal as both bridges open it (main/account.ts, web/bridge.ts): only an
// address there opens, and what the rep reads when it can't, or when a Plan change can't be made.

/** Where Stripe's customer portal is. */
export const STRIPE_PORTAL = "https://billing.stripe.com/";

/** What the rep reads when Stripe's page can't be opened and the gateway gave no reason. */
export const COULDNT_OPEN_STRIPE = "Atlas couldn't open Stripe. Try again.";

/** What the rep reads when a cancel or keep didn't go through and the gateway gave no reason. */
export const COULDNT_CHANGE_PLAN = "Atlas couldn't change your plan. Try again.";

/** Whether `url` is Stripe's portal, the only address Billing opens. */
export const isStripePortal = (url: string | undefined): url is string =>
  !!url && url.startsWith(STRIPE_PORTAL);
