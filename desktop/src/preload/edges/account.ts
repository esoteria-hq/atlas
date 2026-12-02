// window.atlas.account: the user's Account and Plan as the gateway answers them, with this
// computer's key. Main answers in main/account.ts (`answerAccount`); the website, web/bridge.ts.
import type {
  AccountView,
  BillingCancelReason,
  BillingStep,
  BillingView,
  InviteView,
  PlanView,
} from "../../contract/generated";
import type { CardBox, CardHost } from "../bridge";
import { absent, edge, invoke } from "../edge";

declare module "../bridge" {
  interface AtlasBridge {
    /** The user's Account as the gateway answers it, with this computer's key (main/account.ts):
     * the browsers and computers signed in, this one marked. The engine can't read these. */
    account: {
      /** Null where no gateway answers (development, or out of reach). */
      get(): Promise<AccountView | null>;
      /** Signs one Device out; how many were. Rejects when the gateway refuses. */
      signOut(deviceId: string): Promise<number>;
      /** The Account's Plan as the gateway answers it; null where none answers. */
      plan(): Promise<PlanView | null>;
      /** The Plan's page at the user's server, where it is started, restarted, managed, and the
       * Account deleted (`asked` "delete": at its delete form): in the user's browser from the app,
       * in the tab at the website. */
      openPlan(asked?: "delete"): Promise<void>;
      /** Paying for a Plan: Stripe's checkout in the tab at the website; from the app, the Plan's
       * page in the user's browser, where they're signed in. */
      startPlan(): Promise<void>;
      /** The card and newest invoices Stripe holds for the Plan; null where no gateway answers. */
      billing(): Promise<BillingView | null>;
      /** Stripe's own page at one step (change the card, every invoice, cancel): in the user's
       * browser from the app, in the tab at the website. Null once it opened, else why not, in
       * words for the user. */
      openBilling(to: BillingStep): Promise<string | null>;
      /** The Plan cancelled at the end of the month paid for, with the user's reason when they gave
       * one: null once done, else why not, in words for the user. */
      cancelPlan(reason: BillingCancelReason | null): Promise<string | null>;
      /** A cancel undone, so the Plan renews again: null once done, else why not. */
      keepPlan(): Promise<string | null>;
      /** The user's invite link, its places left and who joined through it, made at the first
       * ask; null where no gateway answers or the server has no invites. */
      invite(): Promise<InviteView | null>;
      /** The invite's phone page emailed to the user, for when they can't scan it from the
       * screen: null once the server has the ask, else why not, in words for the user. */
      emailInvite(): Promise<string | null>;
      /** Stripe's card box, mounted in `host`, or why not. The website's alone: the Mac app's
       * window never loads Stripe's script, and its Update card opens the website's
       * (docs/adr/2026-10-21-the-card-box-is-stripes-own-frame.md). */
      cardBox?(host: CardHost): Promise<CardBox | string>;
    };
  }
}

export const accountEdge = edge("account", {
  get: invoke("atlas:account"),
  signOut: invoke("atlas:account-sign-out", 1),
  plan: invoke("atlas:account-plan"),
  openPlan: invoke("atlas:account-open-plan", 1),
  // From the app, paying starts on the Plan's page in the user's browser, where they're signed in.
  startPlan: invoke("atlas:account-start-plan"),
  billing: invoke("atlas:account-billing"),
  openBilling: invoke("atlas:account-open-billing", 1),
  cancelPlan: invoke("atlas:account-cancel-plan", 1),
  keepPlan: invoke("atlas:account-keep-plan"),
  invite: invoke("atlas:account-invite"),
  emailInvite: invoke("atlas:account-email-invite"),
  cardBox: absent,
});
