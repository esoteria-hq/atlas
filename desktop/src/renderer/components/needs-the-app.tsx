// What the website can't do, said where it would be (`.scratch/website/spec.md`): one quiet line
// naming what the Atlas app on the rep's computer adds, and Get the Mac app, its download page on
// the rep's server, once one is published (AccountView.mac_app).
import type { ReactNode } from "react";
import type { AccountView } from "../../contract/generated";
import { useAccountView } from "../api/plan";

export function NeedsTheApp({ children }: { children: ReactNode }) {
  return (
    <p role="note" className="m-0 flex flex-wrap items-center gap-x-2 text-meta text-ink-2">
      <span>{children}</span>
      <GetTheMacApp />
    </p>
  );
}

/** What the Mac app adds to Atlas in a browser, wherever the website offers it. */
export const MAC_APP_GIVES =
  "Hold a key anywhere on your Mac to talk to Atlas, record meetings, and use iMessage and Notes.";

/** The Mac app's download page to offer: once one is published, and only to an Account with no
 * computer signed in already (it has the app). */
export function macAppToOffer(account: AccountView | null | undefined): string | null {
  if (!account?.mac_app || account.devices.some((device) => device.kind === "desktop")) return null;
  return account.mac_app;
}

/** Get the Mac app, once one is published; nothing before. */
export function GetTheMacApp() {
  const page = useAccountView().data?.mac_app;
  if (!page) return null;
  return (
    <a href={page} className="text-meta text-ink underline">
      Get the Mac app
    </a>
  );
}
