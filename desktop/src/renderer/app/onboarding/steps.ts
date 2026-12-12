// Onboarding's screens on this computer, as data read from the engine
// (docs/adr/2026-12-05-welcome-has-one-key-and-onboarding-offers-the-mail.md): Which AI while a
// Self-hosted Atlas has none; Connect your mail and calendar while Google or Microsoft is connected
// or connects at one press (Esoteria's built-in desktop app) and the user hasn't gone past it;
// then the permissions. Nothing of it is kept: a reopened window asks what is still due.
import type { ModelKeyView } from "../../../contract/generated";
import { type Connector, connectorId, signsInBuiltIn } from "../../api/connectors";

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

type OnboardingPageKind = Exclude<OnboardingStep["kind"], "reading">;

export interface PageProgress {
  readonly step: number;
  readonly total: number;
}

/** Computes which onboarding page the user is on and how many pages belong to this session. */
export function onboardingPageProgress({
  current,
  sawChooseAi,
  sawMail,
  hasMail,
  hasPermissions,
}: {
  current: OnboardingPageKind;
  sawChooseAi: boolean;
  sawMail: boolean;
  hasMail: boolean;
  hasPermissions: boolean;
}): PageProgress {
  const pages: OnboardingPageKind[] = [];
  if (sawChooseAi || current === "choose-ai") pages.push("choose-ai");
  if (sawMail || hasMail || current === "connect-mail") pages.push("connect-mail");
  if (hasPermissions || current === "permissions") pages.push("permissions");
  const idx = pages.indexOf(current);
  return { step: idx >= 0 ? idx + 1 : 1, total: Math.max(pages.length, 1) };
}

export function hasMailOffers(
  connectors: readonly Connector[] | null | undefined,
  { hosted = false }: { hosted?: boolean } = {},
): boolean {
  return connectors ? mailOffers(connectors, { hosted }).length > 0 : false;
}

/** What onboarding has read: each is undefined while it is coming, and null when it failed. */
export interface OnboardingReads {
  readonly selfHosted: boolean | undefined;
  readonly onWeb?: boolean;
  readonly model: ModelKeyView | null | undefined;
  readonly connectors: readonly Connector[] | null | undefined;
  readonly pastMail: boolean;
}

/** The screen due now; a read that failed skips what it would have asked. */
export function onboardingStep(reads: OnboardingReads): OnboardingStep {
  if (reads.selfHosted === undefined) return { kind: "reading" };
  if (!reads.selfHosted && !reads.onWeb) return { kind: "permissions" };
  if (reads.model === undefined) return { kind: "reading" };
  if (reads.model?.use === "needs-key") return { kind: "choose-ai", model: reads.model };
  if (reads.pastMail) return { kind: "permissions" };
  if (reads.connectors === undefined) return { kind: "reading" };
  const [first, ...rest] = mailOffers(reads.connectors ?? [], { hosted: !reads.selfHosted });
  return first ? { kind: "connect-mail", offers: [first, ...rest] } : { kind: "permissions" };
}

/** Google and Microsoft: connected, however it was; or not yet where the provider's own tile, the
 * one Connect starts from, signs in at one press (through Esoteria's built-in desktop app on a
 * Self-hosted Atlas, or the server's OAuth app on Atlas Cloud). A provider whose Connect would
 * first need the user's own app is left to Connectors. */
function mailOffers(
  connectors: readonly Connector[],
  { hosted }: { hosted: boolean },
): MailOffer[] {
  return MAIL.flatMap((provider): MailOffer[] => {
    const tiles = connectors.filter((c) => connectorId(c) === provider);
    const on = tiles.find((c) => c.status === "on");
    if (on) return [{ provider, connected: true, account: on.identity?.account ?? null }];
    const own = tiles.find((c) => c.id === provider);
    return own && signsInAtOnePress(own, { hosted }) ? [{ provider, connected: false }] : [];
  });
}

function signsInAtOnePress({ connect }: Connector, { hosted }: { hosted: boolean }): boolean {
  if (connect?.kind !== "signIn") return false;
  if (connect.ownApp) return signsInBuiltIn(connect.ownApp);
  return hosted;
}
