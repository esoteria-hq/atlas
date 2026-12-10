// What Home offers under its ask for the user's email, while no mailbox is connected, as onboarding
// connects nothing (docs/adr/2026-11-05-onboarding-connects-nothing.md).
import type { AccountProvider } from "../../../contract/generated";
import { connectorId, useConnectors } from "../../api/connectors";
import { useAccountView } from "../../api/plan";
import { CardMainKey } from "../../components/card-frame";
import { MarkTile } from "../../components/mark";
import { ProviderMark } from "../../components/provider-mark";
import { Button } from "../../components/ui/button";
import { useMailOfferDismissed } from "../../store/dismissed-lines";
import { useNavigator } from "../../store/nav";
import { useSignInHere } from "../cards/use-sign-in-here";
import { NoticeDrawer, SignInProblemNote } from "../connectors";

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
  if (!signIn.here) return <ConnectEmail main={main} />;
  const label = signIn.waiting ? `Waiting for ${name}` : `Signed in as ${email}`;
  const title = signIn.waiting ? label : email;
  const words = [`Sign in to ${name} in your browser.`, signIn.hint].filter(Boolean).join(" ");
  return (
    <div className="mx-auto flex w-[696px] max-w-full flex-col gap-2 text-left">
      <section
        aria-label={label}
        className="flex w-[696px] max-w-full min-w-0 items-center gap-3 rounded-paper bg-paper-2 px-3 py-2.5 text-left text-body shadow-[0_0_0_1px_var(--color-hair)]"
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
            <Button size="sm" variant="quiet" onClick={signIn.reopen}>
              Reopen
            </Button>
          ) : (
            <CardMainKey aria-label={offer.key} onClick={() => void signIn.start()}>
              Connect
            </CardMainKey>
          )}
        </span>
        {signIn.asking && (
          <NoticeDrawer c={signIn.asking} onAgree={signIn.agree} onBack={signIn.back} />
        )}
      </section>
      {!signIn.waiting && signIn.problem && <SignInProblemNote problem={signIn.problem} />}
    </div>
  );
}

function ConnectEmail({ main = false }: { main?: boolean }) {
  const navigator = useNavigator();
  const own = useAccountView().data?.signed_in_with;
  const mail = (useConnectors().data?.connectors ?? [])
    .map(connectorId)
    .filter((id) => id === "google" || id === "microsoft");
  const id = own && mail.includes(own) ? own : mail[0];
  return (
    <span className="flex justify-center">
      <Button
        size="sm"
        variant={main ? "primary" : "quiet"}
        {...(main ? { "data-main-key": "" } : {})}
        onClick={() => navigator.go("connectors", id ? { id } : undefined)}
      >
        Connect email
      </Button>
    </span>
  );
}
