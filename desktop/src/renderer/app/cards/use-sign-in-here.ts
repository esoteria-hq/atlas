// An app's sign-in started where the user is (a chat's Connect card, Home's offer of the account
// they signed in to Atlas with), in the browser, as Grok Bot's connect card is the ask.
import { useQueryClient } from "@tanstack/react-query";
import { reason } from "../../api";
import { CONNECTORS_KEY, SignInNotConnected, useConnectors } from "../../api/connectors";
import { MAIL_ACCOUNT_KEY } from "../../api/mail";
import { useAccountView } from "../../api/plan";
import { useSources } from "../../api/sources";
import { toast } from "../../components/toast";
import { loginHint } from "../../lib/login-hint";
import { useSignInWait } from "../connectors/ConsentSheet";

/** Connect's sign-in for an app that signs in with nothing asked first: the same sign-in its tile's
 * drawer starts (`ConsentSheet`), waited on as long, as the email the user signed in to Atlas with
 * on a first Google or Microsoft connection. `start` is false for any other app, whose own steps
 * are on Connectors (`here` says so up front). A Connect card is settled by the engine once it
 * connects; what reads the mailbox reads it again. */
export function useSignInHere(connector: string, name: string) {
  const sources = useSources();
  const queries = useQueryClient();
  const connectors = useConnectors();
  const account = useAccountView().data;
  const { waiting, wait } = useSignInWait();
  const tile = connectors.data?.connectors.find((c) => c.id === connector);
  const shelf = connectors.data?.shelves.find((each) => each.id === tile?.shelf)?.name;
  const how = tile?.connect;
  const plain =
    how?.kind === "signIn" && !how.fields?.length && !how.beforehand && !how.adminInvite;
  const reread = () => {
    for (const queryKey of [CONNECTORS_KEY, MAIL_ACCOUNT_KEY])
      void queries.invalidateQueries({ queryKey });
  };
  const start = (): boolean => {
    if (!tile || !plain) return false;
    wait(
      (signal) => sources.signInTo(tile.id, signal, undefined, loginHint({ connector, account })),
      reread,
      (gaveUp, error) => {
        reread();
        if (gaveUp)
          toast(
            `Atlas stopped waiting for that sign-in. Nothing changed; press Connect to try again.`,
          );
        else if (!(error instanceof SignInNotConnected))
          toast(`Atlas couldn't start connecting ${name}. ${reason(error)}`);
      },
    );
    return true;
  };
  return {
    start,
    /** Whether this app's sign-in can start here: this server offers it and it asks nothing first. */
    here: !!tile && plain,
    waiting,
    hint: how?.kind === "signIn" ? (how.hint ?? null) : null,
    /** What the app is, as its tile says it: its shelf and what Atlas reads there. */
    about: [shelf, tile?.reads].filter(Boolean).join(" · "),
  };
}
