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

export interface RegionChoiceField {
  id: string;
  label: string;
  value?: string | null;
  choices: readonly { value: string; label: string }[];
}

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
  const [chosenRegion, setSelectedRegion] = useState<string | null>(null);
  const tiles = connectors.data?.connectors ?? [];
  const tile =
    tiles.find((c) => c.id === connector) ??
    tiles.find((c) => connectorId(c) === connector && needsYou(c)) ??
    tiles.find((c) => connectorId(c) === connector);
  const shelf = connectors.data?.shelves.find((each) => each.id === tile?.shelf)?.name;
  const how = tile?.connect;
  const fields = how?.kind === "signIn" ? (how.fields ?? []) : [];
  const onlyField = fields.length === 1 ? fields[0] : null;
  const singleChoice =
    onlyField?.kind === "choice" && onlyField.choices.length > 0 ? onlyField : null;
  const plain =
    how?.kind === "signIn" &&
    signsInNow(how.ownApp ?? null) &&
    (fields.length === 0 || singleChoice !== null) &&
    !how.beforehand &&
    !how.adminInvite;
  const regionField: RegionChoiceField | null = plain ? singleChoice : null;
  const defaultRegion = regionField
    ? (regionField.value ?? regionField.choices[0]?.value ?? "")
    : "";
  const selectedRegion =
    regionField && chosenRegion && regionField.choices.some((c) => c.value === chosenRegion)
      ? chosenRegion
      : defaultRegion;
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
    const settings = regionField ? { [regionField.id]: selectedRegion } : undefined;
    wait(
      (signal, shown) =>
        connectorsApi.signInTo(to.id, signal, settings, as, shown, (startedUrl) =>
          setUrl(startedUrl),
        ),
      reread,
      (gaveUp, error) => {
        reread();
        if (gaveUp)
          toast(
            `Atlas stopped waiting for that sign-in. Nothing changed; press Connect to try again.`,
          );
        else if (error instanceof SignInNotConnected) {
          const adminLink =
            "adminLink" in error && typeof error.adminLink === "string" ? error.adminLink : null;
          setSignInProblem({ text: error.message, adminLink });
        } else if (to.connect?.kind === "signIn" && to.connect.orKey)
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
  const tileProblem = tile?.issue?.signInProblem ?? null;
  const problem = waiting
    ? null
    : tileProblem
      ? {
          text: tileProblem.text,
          adminLink: tileProblem.adminLink ?? signInProblem?.adminLink ?? null,
        }
      : signInProblem;
  return {
    start,
    reopen,
    copyLink,
    url: activeUrl,
    here: !!tile && plain,
    regionField,
    selectedRegion,
    setSelectedRegion,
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
    problem,
    lostProblem: !waiting && tile && needsYou(tile) ? (tile.issue?.problem ?? null) : null,
    keyFallback,
    hint: how?.kind === "signIn" ? (how.hint ?? null) : null,
    about: [shelf, tile?.reads].filter(Boolean).join(" · "),
  };
}
