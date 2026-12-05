// Onboarding's screens on this computer, as data read from the engine
// (docs/adr/2026-12-05-welcome-has-one-key-and-onboarding-offers-the-mail.md).
import type { ModelKeyView } from "../../../contract/generated";
import { type Connector, signsInBuiltIn } from "../../api/connectors";

export type MailProvider = "google" | "microsoft";

const MAIL: readonly MailProvider[] = ["google", "microsoft"];

export type MailOffer =
  | { readonly provider: MailProvider; readonly connected: false }
  | { readonly provider: MailProvider; readonly connected: true; readonly account: string | null };

export type OnboardingStep =
  | { readonly kind: "reading" }
  | { readonly kind: "choose-ai"; readonly model: ModelKeyView }
  | { readonly kind: "connect-mail"; readonly offers: readonly [MailOffer, ...MailOffer[]] }
  | { readonly kind: "permissions" };

/** What onboarding has read: each is undefined while it is coming, and null when it failed. */
export interface OnboardingReads {
  readonly selfHosted: boolean | undefined;
  readonly model: ModelKeyView | null | undefined;
  readonly connectors: readonly Connector[] | null | undefined;
  readonly pastMail: boolean;
}

/** The screen due now; a read that failed skips what it would have asked. */
export function onboardingStep(reads: OnboardingReads): OnboardingStep {
  if (reads.selfHosted === undefined) return { kind: "reading" };
  if (!reads.selfHosted) return { kind: "permissions" };
  if (reads.model === undefined) return { kind: "reading" };
  if (reads.model?.use === "needs-key") return { kind: "choose-ai", model: reads.model };
  if (reads.pastMail) return { kind: "permissions" };
  if (reads.connectors === undefined) return { kind: "reading" };
  const [first, ...rest] = mailOffers(reads.connectors ?? []);
  return first ? { kind: "connect-mail", offers: [first, ...rest] } : { kind: "permissions" };
}

/** Google and Microsoft where Esoteria's built-in desktop app signs in to them: connected however
 * it was, while any of the provider's tiles signs in at one press; or not yet where the provider's
 * own tile, the one Connect starts from, does. */
function mailOffers(connectors: readonly Connector[]): MailOffer[] {
  return MAIL.flatMap((provider): MailOffer[] => {
    const tiles = connectors.filter((c) => (c.connector ?? c.id) === provider);
    const on = tiles.find((c) => c.status === "on");
    if (on)
      return tiles.some(signsInAtOnePress)
        ? [{ provider, connected: true, account: on.account ?? null }]
        : [];
    const own = tiles.find((c) => c.id === provider);
    return own && signsInAtOnePress(own) ? [{ provider, connected: false }] : [];
  });
}

function signsInAtOnePress({ connect }: Connector): boolean {
  return connect?.kind === "signIn" && !!connect.ownApp && signsInBuiltIn(connect.ownApp);
}
