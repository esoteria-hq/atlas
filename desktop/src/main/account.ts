// The user's Account as the gateway answers it, with this computer's key (atlas/api/contracts/
// account.py, plan.py, billing.py, invite.py): who signs in, the Devices signed in, signing them
// out, its Plan and what Stripe holds for it, Stripe's own page opened at one step, and its invite
// link. The engine can't
// read these, so the window reaches them through window.atlas.account, never its socket.
import {
  answerOf,
  contractAnswer,
  COULDNT_EMAIL_INVITE,
  inviteOf,
  refusalOf,
} from "../shared/gateway-answer";
import { shell } from "electron";
import {
  type AccountView,
  type BillingCancelReason,
  type BillingStep,
  type BillingView,
  isAccountSignOutResult,
  isAccountView,
  isBillingView,
  type InviteView,
  isPlanView,
  type PlanView,
} from "../contract/generated";
import { clientHeaders } from "../shared/client-version";
import { COULDNT_CHANGE_PLAN, COULDNT_OPEN_STRIPE, isStripePortal } from "../shared/stripe-portal";
import { type Connection, readConnection } from "./connection";
import { accountEdge } from "../preload/edges/account";
import { answer } from "./answer";

const TIMEOUT_MS = 10_000;

/** The Account, or null where none answers: no server set up, a server with no gateway in front
 * (development), or one out of reach. */
export async function readAccount(server: Connection | null): Promise<AccountView | null> {
  if (!server) return null;
  try {
    const response = await fetch(`${server.serverUrl}/account`, {
      headers: clientHeaders(server.token),
      signal: AbortSignal.timeout(TIMEOUT_MS),
    });
    return response.ok ? await contractAnswer(response, isAccountView) : null;
  } catch {
    return null;
  }
}

/** The Account's Plan, or null where none answers. */
export async function readPlan(server: Connection | null): Promise<PlanView | null> {
  if (!server) return null;
  try {
    const response = await fetch(`${server.serverUrl}/account/plan`, {
      headers: clientHeaders(server.token),
      signal: AbortSignal.timeout(TIMEOUT_MS),
    });
    return response.ok ? await contractAnswer(response, isPlanView) : null;
  } catch {
    return null;
  }
}

/** The Account's invite link, its places left and its guests; null with no gateway set up or a
 * server without invites (its 404). A gateway out of reach, or any other answer, rejects, so
 * Settings offers Try again rather than saying the server has no invites. */
export async function readInvite(server: Connection | null): Promise<InviteView | null> {
  if (!server) return null;
  const response = await fetch(`${server.serverUrl}/account/invite`, {
    headers: clientHeaders(server.token),
    signal: AbortSignal.timeout(TIMEOUT_MS),
  });
  return inviteOf(response);
}

/** Asks the gateway to email the user their invite's phone page (the builder sends it within a
 * minute): null once asked, else why not, in words for the user. */
export async function emailInvite(server: Connection | null): Promise<string | null> {
  if (!server) return "Atlas isn't set up on this computer.";
  try {
    const response = await fetch(`${server.serverUrl}/account/invite/email`, {
      method: "POST",
      headers: clientHeaders(server.token),
      signal: AbortSignal.timeout(TIMEOUT_MS),
    });
    if (response.ok) return null;
    return refusalOf(await answerOf(response)) ?? COULDNT_EMAIL_INVITE;
  } catch {
    return COULDNT_EMAIL_INVITE;
  }
}

/** The Plan's page at the rep's own server, in their browser, where they're signed in to the
 * website (the app signed in through it). */
export async function openPlan(server: Connection | null, asked?: "delete"): Promise<void> {
  if (server) await shell.openExternal(`${server.serverUrl}/plan${asked ? "?delete=1" : ""}`);
}

/** Paying for a Plan: the Plan's page in the rep's browser, told it came from the app, so once paid
 * it sends them back here rather than into Atlas in the browser. */
export async function startPlan(
  server: Connection | null,
  open: (url: string) => Promise<void> = (url) => shell.openExternal(url),
): Promise<void> {
  if (server) await open(`${server.serverUrl}/plan?from=app`);
}

/** The card and newest invoices Stripe holds for the Plan, or null where none answers. */
export async function readBilling(server: Connection | null): Promise<BillingView | null> {
  if (!server) return null;
  try {
    const response = await fetch(`${server.serverUrl}/account/billing`, {
      headers: clientHeaders(server.token),
      signal: AbortSignal.timeout(TIMEOUT_MS),
    });
    return response.ok ? await contractAnswer(response, isBillingView) : null;
  } catch {
    return null;
  }
}

/** Stripe's customer portal at one step, in the rep's browser: null once it opened, else why
 * not, in words for the rep. The card step opens the website's own card box instead where the
 * server has one, since Stripe's box never loads in this app's window
 * (docs/adr/2026-10-21-the-card-box-is-stripes-own-frame.md). */
export async function openBilling(
  server: Connection | null,
  to: BillingStep,
  open: (url: string) => Promise<void> = (url) => shell.openExternal(url),
): Promise<string | null> {
  if (!server) return "Atlas isn't set up on this computer.";
  if (to === "card" && (await readBilling(server))?.card_box) {
    await open(`${server.serverUrl}/?card=1#billing`);
    return null;
  }
  try {
    const response = await fetch(`${server.serverUrl}/account/billing/stripe`, {
      method: "POST",
      headers: { ...clientHeaders(server.token), "Content-Type": "application/json" },
      body: JSON.stringify({ to }),
      signal: AbortSignal.timeout(TIMEOUT_MS),
    });
    const answer = await answerOf(response);
    if (!response.ok) return refusalOf(answer) ?? COULDNT_OPEN_STRIPE;
    const url = answer["url"];
    if (typeof url !== "string" || !isStripePortal(url)) return COULDNT_OPEN_STRIPE;
    await open(url);
    return null;
  } catch {
    return COULDNT_OPEN_STRIPE;
  }
}

/** The Plan cancelled at the end of the month paid for (`renews` false, with the rep's `reason`),
 * or that undone: null once done, else why not, in words for the rep. */
export async function setRenewing(
  server: Connection | null,
  renews: boolean,
  reason: BillingCancelReason | null,
): Promise<string | null> {
  if (!server) return "Atlas isn't set up on this computer.";
  try {
    const response = await fetch(
      `${server.serverUrl}/account/billing/${renews ? "keep" : "cancel"}`,
      {
        method: "POST",
        headers: { ...clientHeaders(server.token), "Content-Type": "application/json" },
        body: JSON.stringify(renews || !reason ? {} : { reason }),
        signal: AbortSignal.timeout(TIMEOUT_MS),
      },
    );
    if (response.ok) return null;
    return refusalOf(await answerOf(response)) ?? COULDNT_CHANGE_PLAN;
  } catch {
    return COULDNT_CHANGE_PLAN;
  }
}

/** Signs out one of the Account's Devices; how many were (0 for one already out). */
export function signOutDevice(server: Connection | null, deviceId: string): Promise<number> {
  return post(server, `/account/devices/${encodeURIComponent(deviceId)}/sign-out`);
}

/** This computer's own Device, ended at the gateway as it signs out. A desktop key never
 * expires, so a gateway out of reach fails the sign-out, nothing changed; a key the gateway no
 * longer takes, or a server with no gateway (development), has nothing left to end. */
export async function signOutHere(server: Connection | null): Promise<void> {
  if (!server) return;
  const response = await fetch(`${server.serverUrl}/account/sign-out`, {
    method: "POST",
    headers: clientHeaders(server.token),
    signal: AbortSignal.timeout(TIMEOUT_MS),
  });
  if (!response.ok && response.status !== 401 && response.status !== 404)
    throw new Error(`The server answered ${response.status}.`);
}

async function post(server: Connection | null, path: string): Promise<number> {
  if (!server) throw new Error("Atlas isn't set up on this computer.");
  const response = await fetch(server.serverUrl + path, {
    method: "POST",
    headers: clientHeaders(server.token),
    signal: AbortSignal.timeout(TIMEOUT_MS),
  });
  if (!response.ok) throw new Error(`The server answered ${response.status}.`);
  return (await contractAnswer(response, isAccountSignOutResult)).signed_out;
}

/** window.atlas.account (preload/edges/account.ts), with this computer's key read fresh on every
 * call, so a reconnect picks up an edited client.json. */
export function answerAccount(): void {
  answer(accountEdge, {
    get: () => readAccount(readConnection()),
    signOut: (_event, deviceId) => signOutDevice(readConnection(), deviceId),
    plan: () => readPlan(readConnection()),
    openPlan: (_event, asked: unknown) =>
      openPlan(readConnection(), asked === "delete" ? "delete" : undefined),
    startPlan: () => startPlan(readConnection()),
    billing: () => readBilling(readConnection()),
    openBilling: (_event, to) => openBilling(readConnection(), to),
    cancelPlan: (_event, reason) => setRenewing(readConnection(), false, reason),
    keepPlan: () => setRenewing(readConnection(), true, null),
    invite: () => readInvite(readConnection()),
    emailInvite: () => emailInvite(readConnection()),
  });
}
