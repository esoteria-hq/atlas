// Stripe's customer portal as both bridges open it: only an address there opens.

export const STRIPE_PORTAL = "https://billing.stripe.com/";

export const COULDNT_OPEN_STRIPE = "Atlas couldn't open Stripe. Try again.";

export const COULDNT_CHANGE_PLAN = "Atlas couldn't change your plan. Try again.";

export const isStripePortal = (url: string | undefined): url is string =>
  !!url && url.startsWith(STRIPE_PORTAL);
