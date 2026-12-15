// An app's sign-in started where the user is (a chat's Connect card, Home's offer, onboarding), in
// the browser. An app with a notice (`connectors/data-notice.tsx`) says it first: `start` opens it
// (`asking`, which the caller draws as a `NoticeDrawer`), and only its Agree starts the sign-in.
import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { reason } from "../../api";
import {
  type Connector,
  type ConnectorSignInProblem,
  CONNECTORS_KEY,
  type PastedKeys,
  SignInNotConnected,
  connectorId,
  needsYou,
  signsInNow,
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
  const { stage, waiting, stillWaiting, wait } = useSignInWait();
  const [asking, setAsking] = useState(false);
  const [url, setUrl] = useState<string | null>(null);
  const [signInProblem, setSignInProblem] = useState<ConnectorSignInProblem | null>(null);
  const [keyFallback, setKeyFallback] = useState<{ message: string; keys: PastedKeys } | null>(
    null,
  );
  const tiles = connectors.data?.connectors ?? [];
  const tile =
    tiles.find((c) => c.id === connector) ??
    tiles.find((c) => connectorId(c) === connector && needsYou(c)) ??
    tiles.find((c) => connectorId(c) === connector);
  const shelf = connectors.data?.shelves.find((each) => each.id === tile?.shelf)?.name;
  const how = tile?.connect;
  const plain =
    how?.kind === "signIn" &&
    signsInNow(how.ownApp ?? null) &&
    !how.fields?.length &&
    !how.beforehand &&
    !how.adminInvite;
  const reread = () => {
    clearAccountCache(engine);
    for (const queryKey of [CONNECTORS_KEY, MAIL_ACCOUNT_KEY])
      void queries.invalidateQueries({ queryKey });
  };
  const notice = tile && noticeOf(tile) ? tile : null;
  const go = (to: Connector) => {
    setUrl(null);
    setSignInProblem(null);
    setKeyFallback(null);
    const as = needsYou(to) ? undefined : loginHint({ connector, account });
    wait(
      (signal, shown) =>
        connectorsApi.signInTo(to.id, signal, undefined, as, shown, (startedUrl) =>
          setUrl(startedUrl),
        ),
      reread,
      (gaveUp, error) => {
        reread();
        if (gaveUp)
          toast(
            `Atlas stopped waiting for that sign-in. Nothing changed; press Connect to try again.`,
          );
        else if (error instanceof SignInNotConnected)
          setSignInProblem({ text: error.message, adminLink: null });
        else if (to.connect?.kind === "signIn" && to.connect.orKey)
          setKeyFallback({ message: reason(error), keys: to.connect.orKey.keys });
        else toast(`Atlas couldn't start connecting ${name}. ${reason(error)}`);
      },
    );
  };
  const start = (): boolean => {
    if (!tile || !plain) return false;
    if (notice) setAsking(true);
    else go(tile);
    return true;
  };
  const reopen = () => {
    if (tile && plain) go(tile);
  };
  const activeUrl = waiting && stage.kind !== "code" ? url : null;
  const copyLink = activeUrl
    ? () => {
        void navigator.clipboard?.writeText(activeUrl);
      }
    : null;
  return {
    start,
    reopen,
    copyLink,
    url: activeUrl,
    here: !!tile && plain,
    loading: connectors.isPending,
    asking: asking ? notice : null,
    agree: () => {
      setAsking(false);
      if (tile) go(tile);
    },
    back: () => setAsking(false),
    waiting,
    stillWaiting,
    code: stage.kind === "code" ? stage.code : null,
    problem: waiting ? null : (tile?.issue?.signInProblem ?? signInProblem),
    lostProblem: !waiting && tile && needsYou(tile) ? (tile.issue?.problem ?? null) : null,
    keyFallback,
    hint: how?.kind === "signIn" ? (how.hint ?? null) : null,
    about: [shelf, tile?.reads].filter(Boolean).join(" · "),
  };
}
