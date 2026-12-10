// An app's sign-in started where the user is (a chat's Connect card, Home's offer, onboarding), in
// the browser. An app with a notice (`connectors/data-notice.tsx`) says it first: `start` opens it
// (`asking`, which the caller draws as a `NoticeDrawer`), and only its Agree starts the sign-in.
import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { reason } from "../../api";
import {
  type Connector,
  CONNECTORS_KEY,
  SignInNotConnected,
  useConnectors,
} from "../../api/connectors";
import { clearAccountCache } from "../../api/engine-account";
import { useEngine } from "../../api/engine-context";
import { MAIL_ACCOUNT_KEY } from "../../api/mail";
import { useAccountView } from "../../api/plan";
import { useConnectorsApi } from "../../api/engine-connectors";
import { toast } from "../../components/toast";
import { loginHint } from "../../lib/login-hint";
import { useSignInWait } from "../connectors/ConsentSheet";
import { noticeOf } from "../connectors/data-notice";

export function useSignInHere(connector: string, name: string) {
  const engine = useEngine();
  const connectorsApi = useConnectorsApi();
  const queries = useQueryClient();
  const connectors = useConnectors();
  const account = useAccountView().data;
  const { waiting, wait } = useSignInWait();
  const [asking, setAsking] = useState(false);
  const tile = connectors.data?.connectors.find((c) => c.id === connector);
  const shelf = connectors.data?.shelves.find((each) => each.id === tile?.shelf)?.name;
  const how = tile?.connect;
  const plain =
    how?.kind === "signIn" && !how.fields?.length && !how.beforehand && !how.adminInvite;
  const reread = () => {
    clearAccountCache(engine);
    for (const queryKey of [CONNECTORS_KEY, MAIL_ACCOUNT_KEY])
      void queries.invalidateQueries({ queryKey });
  };
  const notice = tile && noticeOf(tile) ? tile : null;
  const go = (to: Connector) =>
    wait(
      (signal) =>
        connectorsApi.signInTo(to.id, signal, undefined, loginHint({ connector, account })),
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
  const start = (): boolean => {
    if (!tile || !plain) return false;
    if (notice) setAsking(true);
    else go(tile);
    return true;
  };
  return {
    start,
    here: !!tile && plain,
    asking: asking ? notice : null,
    agree: () => {
      setAsking(false);
      if (tile) go(tile);
    },
    back: () => setAsking(false),
    waiting,
    hint: how?.kind === "signIn" ? (how.hint ?? null) : null,
    about: [shelf, tile?.reads].filter(Boolean).join(" · "),
  };
}
