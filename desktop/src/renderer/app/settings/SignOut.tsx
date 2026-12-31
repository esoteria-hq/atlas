// Signing this computer out of Atlas: the key, what it asks first, and the way back.
import { useQuery } from "@tanstack/react-query";
import { useId, useState } from "react";
import { connectorId } from "../../api/connectors";
import { useAccountApi } from "../../api/engine-account";
import { useConnectorsApi } from "../../api/engine-connectors";
import type { ConnectedMailAccount, MailProvider } from "../../api/mail";
import { useAccountView } from "../../api/plan";
import {
  atlasPlaceQuery,
  useEngineComputer,
  useEngineHere,
  useSelfHosted,
  useSignsInHere,
} from "../../api/self-hosted";
import { toast } from "../../components/toast";
import { Button } from "../../components/ui/button";
import { attempt } from "../../lib/attempt";
import { deviceWord, onTheWeb } from "../../lib/platform";
import { useNavigator } from "../../store/nav";
import { useOffline } from "../../store/reach";
import { Confirm, OffNote } from "./settings-parts";

export const MAIL_PROVIDER_NAME: Readonly<Record<MailProvider, string>> = {
  google: "Google",
  microsoft: "Microsoft",
};

/** A Sign out from the user's own Atlas, in three lines: every window on its key stops at once;
 * what this computer deletes; the way back: Sign in on this computer for the Atlas its installer
 * set up (`signsInHere`), atlas setup for another one here, else a connect code from the computer
 * it runs on (`elsewhere`, its name). */
function selfHostedSignOutWords({
  elsewhere,
  signsInHere,
}: {
  elsewhere: string | null;
  signsInHere: boolean;
}): readonly [string, string, string] {
  const here = `this ${deviceWord()}`;
  const cut = "Every window signed in with this key stops working at once: this one,";
  return [
    elsewhere === null
      ? `${cut} and any on other computers connected to this Atlas.`
      : `${cut} ${elsewhere}'s own, and any on other computers connected to the Atlas on ${elsewhere}.`,
    `On ${here}, Atlas also deletes what it kept for you here: drafts, Glances not yet sent, saved copies of pages, and its log. A meeting still recording stops and is saved to your Atlas first, with any recording waiting to be sent; one that can't be sent is deleted. Your chats, what Atlas knows and your connections stay in your Atlas.`,
    elsewhere !== null
      ? `To come back, run atlas connect on ${elsewhere} and paste its code here.`
      : signsInHere
        ? `To come back, press Sign in on ${here}.`
        : `To come back, run atlas setup on ${here}.`,
  ];
}

async function disconnectConnectedMail(
  connectorsApi: ReturnType<typeof useConnectorsApi>,
  mailAccount: ConnectedMailAccount,
): Promise<void> {
  const { connectors } = await connectorsApi.connectors();
  const target = mailAccount.account.toLowerCase();
  const matching = connectors.filter(
    (c) =>
      (c.status === "on" || c.status === "need") &&
      connectorId(c) === mailAccount.provider &&
      (!c.identity?.account || c.identity.account.toLowerCase() === target),
  );
  for (const connection of matching) {
    await connectorsApi.disconnect(connection.id, "keep");
  }
}

/** Atlas's one Sign out, its key and what it asks first: Settings' Account, and the Plan's screen,
 * where the Plan stops Atlas (`planStopped`), so the recordings Sign out sends first can't go. */
export function SignOut({
  mailAccount = null,
  planStopped = false,
}: {
  mailAccount?: ConnectedMailAccount | null;
  planStopped?: boolean;
}) {
  const accountApi = useAccountApi();
  const connectorsApi = useConnectorsApi();
  const navigator = useNavigator();
  const offline = useOffline();
  const account = useAccountView();
  const selfHosted = useSelfHosted();
  const here = useEngineHere();
  const computer = useEngineComputer();
  const place = useQuery({ ...atlasPlaceQuery(), enabled: selfHosted && here === false }).data;
  const elsewhere = place?.on === "another-computer" ? place : null;
  const signsInHere = useSignsInHere(selfHosted && here === true);
  const everyComputer = account.isSuccess && account.data === null;
  const localDesktop = selfHosted && !onTheWeb();
  const [asking, setAsking] = useState(false);
  const [disconnectMail, setDisconnectMail] = useState(false);
  const [leaving, setLeaving] = useState(false);
  const disconnectId = useId();
  const mailProviderName = mailAccount ? MAIL_PROVIDER_NAME[mailAccount.provider] : null;
  const closeAsk = () => {
    setAsking(false);
    setDisconnectMail(false);
  };
  const signOut = async () => {
    setLeaving(true);
    if (localDesktop && mailAccount && disconnectMail) {
      const disconnected = await attempt(disconnectConnectedMail(connectorsApi, mailAccount));
      if (!disconnected.ok) {
        toast(
          `Atlas could not disconnect ${MAIL_PROVIDER_NAME[mailAccount.provider]}. Nothing changed.`,
        );
        setLeaving(false);
        return;
      }
    }
    const left = await attempt(accountApi.signOut());
    if (!left.ok) {
      toast("Atlas could not sign you out. Nothing changed.");
      setLeaving(false);
      return;
    }
    navigator.go("signedOut");
  };
  return (
    <>
      <span data-ui-anchor="sign-out" className="flex flex-none">
        <SignOutKey
          planStopped={planStopped}
          disabled={offline}
          onClick={() => {
            setDisconnectMail(false);
            setAsking(true);
          }}
        />
      </span>
      {asking && (
        <Confirm
          title="Sign out of Atlas?"
          keep="Stay signed in"
          go="Sign out"
          going="Signing out"
          busy={leaving}
          offline={offline}
          onKeep={closeAsk}
          onGo={() => void signOut()}
        >
          {localDesktop ? (
            <>
              {selfHostedSignOutWords({
                elsewhere: here === false ? (elsewhere?.computer ?? "the other computer") : null,
                signsInHere: signsInHere === true,
              }).map((line) => (
                <p key={line} className="m-0 text-body">
                  {line}
                </p>
              ))}
              {mailAccount && mailProviderName && (
                <div className="flex items-start gap-2.5 rounded-paper bg-paper-3 px-3.5 py-2.5 text-body text-ink">
                  <input
                    id={disconnectId}
                    type="checkbox"
                    checked={disconnectMail}
                    disabled={leaving || offline}
                    onChange={(event) => setDisconnectMail(event.target.checked)}
                    className="mt-1 size-4 flex-none accent-ink"
                  />
                  <div className="flex flex-col gap-0.5">
                    <label htmlFor={disconnectId} className="cursor-pointer font-medium text-ink">
                      Also disconnect {mailProviderName} ({mailAccount.account})
                    </label>
                    <span className="text-faint text-ink-3">
                      Leave unchecked to keep {mailProviderName} connected when you come back. Check
                      to revoke {mailProviderName} access now.
                    </span>
                  </div>
                </div>
              )}
            </>
          ) : planStopped && !onTheWeb() ? (
            <PlanStoppedWords email={account.data?.email ?? null} />
          ) : (
            <p className="m-0 text-body">
              {onTheWeb()
                ? selfHosted
                  ? "This browser will be signed out. You can sign in again with a connect code or your profile token. Your other devices stay signed in, and your data stays."
                  : "This browser will be signed out. You can sign in again with your work account. Your other devices stay signed in, and your data stays."
                : everyComputer
                  ? `This signs out every computer that uses this Atlas, this one too. To sign back in, run atlas setup on ${computer}. Your chats, what Atlas knows and your connections stay.`
                  : "Atlas stops working on this computer until esoteria signs it back in. Your other computers stay signed in, and your data stays."}
            </p>
          )}
          {offline && <OffNote waits="Signing out waits" />}
        </Confirm>
      )}
    </>
  );
}

function PlanStoppedWords({ email }: { email: string | null }) {
  const here = `this ${deviceWord()}`;
  const lost = useRecordingsLost();
  return (
    <>
      <p className="m-0 text-body">
        Atlas signs out{email && ` of ${email}`} on {here}. You can then sign in with another
        account. Your other computers stay signed in, and your data stays.
      </p>
      {lost && <p className="m-0 text-body font-medium text-ink">{lost}</p>}
    </>
  );
}

/** What signing out deletes of the meetings recorded here: a Plan that stops Atlas takes no
 * recording, so none waiting can be sent first. */
function useRecordingsLost(): string | null {
  const here = `this ${deviceWord()}`;
  const read = useQuery({
    queryKey: ["recordings-waiting"],
    queryFn: () => window.atlas.meetings.state(),
    gcTime: 0,
  });
  if (read.isError) return `Any meeting recording on ${here} that hasn't reached Atlas is deleted.`;
  if (!read.data) return null;
  const waiting = (read.data.pending_uploads ?? 0) + (read.data.state === "idle" ? 0 : 1);
  if (waiting === 0) return null;
  return waiting === 1
    ? `1 meeting recording on ${here} hasn't reached Atlas, and can't while your plan is stopped. Signing out deletes it.`
    : `${waiting} meeting recordings on ${here} haven't reached Atlas, and can't while your plan is stopped. Signing out deletes them.`;
}

function SignOutKey({
  planStopped,
  disabled,
  onClick,
}: {
  planStopped: boolean;
  disabled: boolean;
  onClick: () => void;
}) {
  return (
    <Button variant="quiet" size="sm" disabled={disabled} onClick={onClick}>
      {planStopped ? "Sign out" : "Sign out of Atlas"}
    </Button>
  );
}
