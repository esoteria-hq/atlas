// What Home offers under its ask for the user's email, while no mailbox is connected. Onboarding
// connects nothing (docs/adr/2026-11-05-onboarding-connects-nothing.md), and the mail it offers a
// Self-hosted Atlas may be passed with Not now, so Home's first screen offers the account
// they signed in to Atlas with, filled in: its email, what one sign-in there brings (its mail and
// its calendar), a key that starts that sign-in right here as that email, and Not now, which folds
// the offer to the single Connect email key on this computer. An account from neither Google nor
// Microsoft, or a server that can't sign in to its provider, gets Connect email alone.
import type { AccountProvider } from "../../../contract/generated";
import { useConnectors } from "../../api/connectors";
import { useAccountView } from "../../api/plan";
import { CardMainKey } from "../../components/card-frame";
import { MarkTile } from "../../components/mark";
import { ProviderMark } from "../../components/provider-mark";
import { Button } from "../../components/ui/button";
import { useMailOfferDismissed } from "../../store/dismissed-lines";
import { useNavigator } from "../../store/nav";
import { useSignInHere } from "../cards/use-sign-in-here";

/** What one sign-in to each provider brings, the name of the key that starts it (it reads
 * "Connect"), and whose mark it wears. */
const OFFERS: Record<AccountProvider, { key: string; brings: string[]; mark: string }> = {
  google: {
    key: "Connect Gmail and Calendar",
    brings: ["Gmail", "Google Calendar"],
    mark: "Google",
  },
  microsoft: {
    key: "Connect Outlook and Calendar",
    brings: ["Outlook mail", "Outlook Calendar"],
    mark: "Microsoft",
  },
};

/** The offer of the account the user signed in with, else Connect email; nothing until both the
 * Account and the connectors are read, so one never turns into the other as they land. */
/** `main` on first run (R30): the Connect email key is Home's one act, the black main key. */
export function ConnectMail({ main = false }: { main?: boolean }) {
  const account = useAccountView();
  const connectors = useConnectors();
  const { dismissed, dismiss } = useMailOfferDismissed();
  const own = account.data?.signed_in_with;
  const email = account.data?.email;
  if (account.isPending || connectors.isPending) return null;
  const offered = !!own && connectors.data?.connectors.some((c) => c.id === own);
  if (dismissed || !own || !email || !offered) return <ConnectEmail main={main} />;
  return <AccountOffer provider={own} email={email} main={main} onNotNow={dismiss} />;
}

/** As a chat's Connect card's row (the closest look there is): the provider's own mark, in its
 * colours as on the sign-in keys, the email with what connecting brings in one plain line under
 * it, then Not now and the key. While the sign-in is open in the browser it says so, breathing a
 * few times and holding (`.working`), with Reopen. The box keeps one width in both, the ask box's
 * under it (Home's 760px column less its padding), so the two line up and the page never jumps as
 * its words change. */
function AccountOffer({
  provider,
  email,
  main,
  onNotNow,
}: {
  provider: AccountProvider;
  email: string;
  main: boolean;
  onNotNow: () => void;
}) {
  const offer = OFFERS[provider];
  const tile = useConnectors().data?.connectors.find((c) => c.id === provider);
  const name = tile?.name ?? provider;
  const signIn = useSignInHere(provider, name);
  // One that asks something before its sign-in has its own steps on Connectors.
  if (!signIn.here) return <ConnectEmail main={main} />;
  const label = signIn.waiting ? `Waiting for ${name}` : `Signed in as ${email}`;
  const title = signIn.waiting ? label : email;
  const words = [`Sign in to ${name} in your browser.`, signIn.hint].filter(Boolean).join(" ");
  return (
    <section
      aria-label={label}
      className="mx-auto flex w-[696px] max-w-full min-w-0 items-center gap-3 rounded-paper bg-paper-2 px-3 py-2.5 text-left text-body shadow-[0_0_0_1px_var(--color-hair)]"
    >
      <MarkTile size="small" label={offer.mark}>
        <ProviderMark provider={provider} />
      </MarkTile>
      <div className="mr-3 flex min-w-0 flex-1 flex-col">
        <p className="m-0 truncate text-body font-medium text-ink" title={title}>
          {title}
        </p>
        {signIn.waiting ? (
          <p role="status" className="working m-0 truncate text-meta text-ink-3" title={words}>
            {words}
          </p>
        ) : (
          <ul
            aria-label="What connecting brings"
            className="m-0 list-none truncate p-0 text-meta text-ink-3"
          >
            {offer.brings.map((thing, at) => (
              <li key={thing} className="inline">
                {at > 0 && <span aria-hidden="true"> and </span>}
                {thing}
              </li>
            ))}
          </ul>
        )}
      </div>
      <span className="flex flex-none items-center gap-1.5">
        <Button size="sm" variant="ghost" onClick={onNotNow}>
          Not now
        </Button>
        {signIn.waiting ? (
          <Button size="sm" variant="quiet" onClick={() => void signIn.start()}>
            Reopen
          </Button>
        ) : (
          <CardMainKey aria-label={offer.key} onClick={() => void signIn.start()}>
            Connect
          </CardMainKey>
        )}
      </span>
    </section>
  );
}

/** The one key under Home's ask for the user's email: it opens the mail connector's own steps on
 * Connectors, as a Connect card's Connect does (the provider they signed in to Atlas with when it
 * is one, else the first mail connector there), or Connectors itself when it lists none. */
function ConnectEmail({ main = false }: { main?: boolean }) {
  const navigator = useNavigator();
  const own = useAccountView().data?.signed_in_with;
  const mail = (useConnectors().data?.connectors ?? [])
    .map((c) => c.connector ?? c.id)
    .filter((id) => id === "google" || id === "microsoft");
  const id = own && mail.includes(own) ? own : mail[0];
  return (
    <span className="flex justify-center">
      <Button
        size="sm"
        // On first run it is Home's one act, the black main key (R30).
        variant={main ? "primary" : "quiet"}
        {...(main ? { "data-main-key": "" } : {})}
        onClick={() => navigator.go("connectors", id ? { id } : undefined)}
      >
        Connect email
      </Button>
    </span>
  );
}
