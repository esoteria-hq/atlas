// A connector's consent drawer (old Atlas apps/desktop/src/renderer/views/atlas/ConnectorsSheet.tsx
// `ConsentSheet`, ConnectorsPanelsMail.tsx `SuitePanel`, ConnectorsPanelsApps.tsx's pasted key,
// ConnectorsPanelParts.tsx, and ConnectorsData.ts's sign-in watch): before the rep connects, what it
// is for, what Atlas reads there, does when the rep asks and always asks the rep first, and
// that disconnecting stops the reading; then its own flow, a sign-in in the rep's browser (with
// what to know before and on the provider's page, and for an app at the rep's own address that
// address first, refused in Atlas's words when it won't do; given up after three minutes, or when
// it comes back unconnected, said with the IT admin's link to copy; where only an admin may sign
// in, a link to send them instead; for a sign-in by a code to type on the provider's page
// (GitHub's), that code to copy and the page opened on the user's word, waited on until the code
// runs out; on an Atlas that signs in through the user's own app with the
// provider, that app saved first, or its token pasted where the provider's sign-in can't come back
// to this Atlas; where Esoteria's desktop app signs in, Connect at once with the own app folded
// away as an alternative; for one that also takes a key, the key folded under "Paste a key
// instead", or in view where only an admin may sign in) or a key Atlas checks before it keeps it,
// with a link to where the key is, then what the connector asks once the key is good (and, where
// only the user's own app could sign in and none is saved, that app folded under the key). Manage
// reuses the flow for a new key or another account. Nothing claims an outcome it didn't have: it is connected when Atlas
// says so.
import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import {
  type AdminLink,
  type Connector,
  CONNECTORS_KEY,
  type HowItConnects,
  type PastedKeys,
  needsYou,
  type SignInCode,
  SignInNotConnected,
  signsInBuiltIn,
} from "../../api/connectors";
import { reason } from "../../api";
import { HEALTH_KEY } from "../../api/health";
import { MAIL_ACCOUNT_KEY } from "../../api/mail";
import { useAccountView } from "../../api/plan";
import { useSources } from "../../api/sources";
import { Drawer } from "../../components/drawer";
import { Icon } from "../../components/icon";
import { toast } from "../../components/toast";
import { Button } from "../../components/ui/button";
import { attempt } from "../../lib/attempt";
import { loginHint } from "../../lib/login-hint";
import { clockOf, weekdayDateOf } from "../../lib/time";
import { cap, possessive } from "../../lib/words";
import { useOffline } from "../../store/reach";
import { ConnectorAsks } from "./ConnectorAsks";
import { ConnectorMark, type Fact, Kv, SignInProblemNote } from "./connector-parts";
import { ALWAYS_ASKS, NOT_SWITCHED_ON } from "./connector-words";
import { MessagingSetup } from "./MessagingSetup";
import { OwnAppInstead, OwnAppSaved, OwnAppSetup } from "./OwnAppSetup";
import { OwnAppTokenInstead, OwnAppTokenSetup } from "./OwnAppTokenSetup";
import { SignInCodeShown } from "./SignInCodeShown";
import { TypedField } from "./TypedField";
import { type LandedKey, usePastedKeys } from "./usePastedKeys";
import { after } from "../../lib/timers";

/** How long Atlas waits for a sign-in to land before it says it stopped waiting. */
const SIGN_IN_WAIT_MS = 3 * 60_000;

/** Once a connector connects, however it did: the toast, then every read that shows it again (the
 * connectors, the mail account, one connection whichever page made it, and the health line). */
export function useLanded(onDone: () => void) {
  const queries = useQueryClient();
  return (said: string) => {
    toast(said);
    for (const queryKey of [CONNECTORS_KEY, MAIL_ACCOUNT_KEY, HEALTH_KEY])
      void queries.invalidateQueries({ queryKey });
    onDone();
  };
}

/** Where a sign-in stands: not started (or over), waiting on the user in their browser, or waiting
 * on them to type the code shown on the provider's page. */
export type SignInStage =
  { kind: "idle" } | { kind: "inBrowser" } | { kind: "code"; code: SignInCode };

const IDLE: SignInStage = { kind: "idle" };

/** A sign-in in the user's browser, waited on for three minutes at most; one by a code, until the
 * code runs out. Closing the drawer stops the wait without a word: the user left it. */
export function useSignInWait() {
  const [stage, setStage] = useState<SignInStage>(IDLE);
  const stop = useRef<AbortController | null>(null);
  useEffect(
    () => () => {
      const controller = stop.current;
      stop.current = null;
      controller?.abort();
    },
    [],
  );
  const wait = (
    run: (signal: AbortSignal, shown: (code: SignInCode) => void) => Promise<string | null>,
    landed: (account: string | null) => void,
    failed: (gaveUp: boolean, error: unknown) => void,
  ) => {
    // A second sign-in (a Connect card's Reopen) stops waiting on the first, unheard.
    const controller = new AbortController();
    const before = stop.current;
    stop.current = controller;
    before?.abort();
    let giveUp = after(SIGN_IN_WAIT_MS, () => controller.abort());
    const shown = (code: SignInCode) => {
      if (stop.current !== controller) return;
      giveUp();
      giveUp = after(code.expiresAt - Date.now(), () => controller.abort());
      setStage({ kind: "code", code });
    };
    setStage({ kind: "inBrowser" });
    run(controller.signal, shown)
      .then(landed, (error: unknown) => {
        if (stop.current === controller) failed(controller.signal.aborted, error);
      })
      .finally(() => {
        giveUp();
        if (stop.current === controller) setStage(IDLE);
      });
  };
  return { stage, waiting: stage.kind !== "idle", wait };
}

export function ConsentSheet({
  c,
  onDone,
  onClose,
  onStepLeft,
}: {
  c: Connector;
  /** It connected. */
  onDone: () => void;
  onClose: () => void;
  /** Its key connected with a step left to show here, before Done. */
  onStepLeft: () => void;
}) {
  const offline = useOffline();
  const landed = useLanded(onDone);
  const verb = needsYou(c) ? "Reconnect" : "Connect";
  // A first Google or Microsoft connection signs in as the email the user signed in to Atlas with.
  const account = useAccountView().data;
  const as = needsYou(c) ? undefined : loginHint({ connector: c.connector ?? c.id, account });
  const facts: Fact[] = [
    ["eye", "Reads", cap(c.reads)],
    ...(c.mayDraft ? [["doc", "When you ask", c.mayDraft] as const] : []),
    ["lock", "Always asks", ALWAYS_ASKS],
  ];
  return (
    <Drawer title={`${verb} ${c.name}`} onClose={onClose}>
      <ConnectorMark c={c} large />
      <p className="m-0 text-body">
        {needsYou(c) && c.note ? `${cap(c.note)}${c.problem ? `: ${c.problem}` : "."} ` : ""}
        {c.purpose || c.what}
      </p>
      <Kv rows={facts} />
      <p className="m-0 text-faint text-ink-3">
        You can disconnect any time. Atlas then stops reading it; nothing it already read is
        deleted.
      </p>
      {offline && (
        <p className="m-0 flex items-center gap-1.5 text-faint text-ink-3">
          <Icon name="globe" size="xs" /> Atlas hasn't answered yet. {verb} when it's back.
        </p>
      )}
      {c.status === "unavailable" || !c.connect ? (
        <p className="m-0 flex items-center gap-1.5 text-faint text-ink-3">
          <Icon name="info" size="xs" /> {c.note || NOT_SWITCHED_ON}
        </p>
      ) : (
        <ConnectFlow c={c} how={c.connect} onDone={landed} as={as} onStepLeft={onStepLeft} />
      )}
    </Drawer>
  );
}

/** A connector's own flow: a sign-in in the rep's browser (with the key it takes instead, for one
 * that takes either), or the keys it takes. While Atlas hasn't
 * answered it is held, not dropped: a key half typed stays. */
export function ConnectFlow({
  c,
  how,
  onDone,
  as,
  onStepLeft,
}: {
  c: Connector;
  how: HowItConnects;
  onDone: (said: string) => void;
  /** The account a sign-in tells its provider to sign in as (`loginHint`). */
  as?: string;
  /** A key connected with a step left to show, before Done. */
  onStepLeft?: () => void;
}) {
  const offline = useOffline();
  // A sign-in Atlas couldn't start opens the key folded under it, the other way in.
  const [keyOpen, setKeyOpen] = useState(false);
  return (
    <fieldset disabled={offline} className="m-0 min-w-0 border-0 p-0">
      {how.kind === "signIn" ? (
        <div className="flex flex-col gap-4">
          <SignIn c={c} how={how} onDone={onDone} as={as} onRefused={() => setKeyOpen(true)} />
          {how.orKey?.shown === "beside" && (
            <div className="flex flex-col gap-2.5">
              <p className="m-0 label text-ink-3">Or paste a {c.name} key</p>
              <PastedKey c={c} how={how.orKey.keys} onDone={onDone} onStepLeft={onStepLeft} />
            </div>
          )}
          {how.orKey?.shown === "folded" && (
            <details
              open={keyOpen}
              onToggle={(event) => setKeyOpen(event.currentTarget.open)}
              className="text-meta text-ink-2"
            >
              <summary className="cursor-pointer">Paste a key instead</summary>
              <div className="pt-3">
                <PastedKey c={c} how={how.orKey.keys} onDone={onDone} onStepLeft={onStepLeft} />
              </div>
            </details>
          )}
        </div>
      ) : (
        <div className="flex flex-col gap-4">
          <PastedKey c={c} how={how} onDone={onDone} onStepLeft={onStepLeft} />
          {how.ownApp &&
            (how.ownApp.kind === "token" ? (
              <OwnAppTokenInstead c={c} app={how.ownApp} onDone={onDone} />
            ) : (
              <OwnAppInstead c={c} app={how.ownApp} />
            ))}
        </div>
      )}
    </fieldset>
  );
}

/** The sign-in's own two sentences: what it lets Atlas read, and what it can never do. */
function SignInWords({ reads, never }: { reads?: string | null; never?: string | null }) {
  return (
    <>
      {reads && <p className="m-0 text-body">{reads}</p>}
      {never && (
        <p className="m-0 text-meta text-ink-2">
          <b>What it can never do:</b> {never}
        </p>
      )}
    </>
  );
}

/** Sign in in the rep's browser: they sign in there, never here, and the drawer closes itself when
 * the connection lands. After three minutes Atlas stops waiting and says so. What the sign-in asks
 * first (an app at the rep's own address: that address, the connection's own filled in on
 * Reconnect) is typed here before the button does anything; Atlas refusing to start is said here,
 * with what was typed still there to fix. */
function SignIn({
  c,
  how,
  onDone,
  as,
  onRefused,
}: {
  c: Connector;
  how: Extract<HowItConnects, { kind: "signIn" }>;
  onDone: (said: string) => void;
  as?: string;
  /** Atlas refused to start the sign-in. */
  onRefused: () => void;
}) {
  const sources = useSources();
  const queries = useQueryClient();
  const { stage, waiting, wait } = useSignInWait();
  const fields = how.fields ?? [];
  const [values, setValues] = useState<Record<string, string>>(() =>
    Object.fromEntries(
      fields.flatMap((f) => {
        const value = c.answers?.[f.id] ?? f.value;
        return value ? [[f.id, value]] : [];
      }),
    ),
  );
  const [refusal, setRefusal] = useState<string | null>(null);
  const ready = fields.every((f) => (values[f.id] ?? "").trim());
  const ownApp = how.ownApp ?? null;
  const builtIn = !!ownApp && signsInBuiltIn(ownApp);
  if (ownApp?.kind === "token" && !builtIn)
    return <OwnAppTokenSetup c={c} app={ownApp} onDone={onDone} />;
  if (ownApp?.kind === "client" && ownApp.clientId === null && !builtIn)
    return <OwnAppSetup c={c} app={ownApp} />;
  const signIn = () => {
    setRefusal(null);
    const answers = fields.length
      ? Object.fromEntries(fields.map((f) => [f.id, (values[f.id] ?? "").trim()]))
      : undefined;
    wait(
      (signal, shown) => sources.signInTo(c.id, signal, answers, as, shown),
      (account) => onDone(account ? `Connected as ${account}.` : "Connected."),
      (gaveUp, error) => {
        // Read again: a sign-in that came back unconnected is said from the tiles' read.
        void queries.invalidateQueries({ queryKey: CONNECTORS_KEY });
        if (gaveUp)
          toast(
            "Atlas stopped waiting for that sign-in. Nothing changed; press Connect to try again.",
          );
        else if (error instanceof SignInNotConnected) return;
        else {
          setRefusal(
            fields.length ? reason(error) : `Atlas couldn't start connecting. ${reason(error)}`,
          );
          onRefused();
        }
      },
    );
  };
  return (
    <div className="flex flex-col gap-3">
      <SignInWords reads={how.reads} never={how.never} />
      {!waiting && c.signInProblem && <SignInProblemNote problem={c.signInProblem} />}
      {how.beforehand && <p className="m-0 text-meta text-ink-2">{how.beforehand}</p>}
      {ownApp?.kind === "client" && !builtIn && !waiting && <OwnAppSaved c={c} app={ownApp} />}
      {!waiting &&
        fields.map((f) => (
          <TypedField
            key={f.id}
            field={f}
            value={values[f.id] ?? ""}
            onChange={(value) => setValues({ ...values, [f.id]: value })}
          />
        ))}
      {refusal && !waiting && (
        <p role="alert" className="m-0 text-meta">
          {refusal}
        </p>
      )}
      {stage.kind === "code" ? (
        <SignInCodeShown code={stage.code} provider={how.provider} />
      ) : stage.kind === "inBrowser" ? (
        <p className="m-0 text-meta text-ink-2">
          Finish signing in in your browser. Atlas opened {how.provider} in a new tab: you sign in
          there, never here, and Atlas never sees your password. {how.hint && `${how.hint} `}This
          panel closes by itself when the connection lands.
        </p>
      ) : (
        <div className="flex">
          <Button
            variant="primary"
            onClick={signIn}
            disabled={!ready}
            aria-label={`Connect ${c.name}`}
          >
            <Icon name="out" size="s" />
            Connect
          </Button>
        </div>
      )}
      {how.adminInvite && !waiting && <SendToAdmin c={c} />}
      {ownApp &&
        builtIn &&
        !waiting &&
        (ownApp.kind === "token" ? (
          <OwnAppTokenInstead c={c} app={ownApp} onDone={onDone} />
        ) : (
          <OwnAppInstead c={c} app={ownApp} />
        ))}
    </div>
  );
}

/** A link for the rep's admin, who opens it to sign in for them: the connection lands in the
 * rep's Atlas. Said with until when it works, to copy. */
function SendToAdmin({ c }: { c: Connector }) {
  const sources = useSources();
  const [link, setLink] = useState<AdminLink | null>(null);
  const [busy, setBusy] = useState(false);
  const [copied, setCopied] = useState(false);
  const send = async () => {
    setBusy(true);
    const made = await attempt(sources.inviteAdmin(c.id));
    if (made.ok) setLink(made.value);
    else toast(`Atlas couldn't make a link for your admin. ${reason(made.error)}`);
    setBusy(false);
  };
  if (!link)
    return (
      <div className="flex">
        <Button
          variant="ghost"
          disabled={busy}
          aria-busy={busy || undefined}
          onClick={() => void send()}
        >
          <Icon name="link" size="s" />
          Send to your admin
        </Button>
      </div>
    );
  return (
    <div className="flex flex-col gap-2 rounded-inset bg-paper-2 p-3 text-meta shadow-[inset_0_0_0_1px_var(--color-hair-2)]">
      <p className="m-0">
        Send this link to your {c.name} admin. They sign in to {c.name} there, and the connection
        lands in your Atlas. It works once, until {weekdayDateOf(link.expiresAt)} at{" "}
        {clockOf(link.expiresAt)}.
      </p>
      <div className="flex items-center gap-2">
        <code
          aria-label={`Link for your ${c.name} admin`}
          className="min-w-0 flex-1 truncate font-mono text-faint text-ink-2"
        >
          {link.url}
        </code>
        <Button
          variant="ghost"
          size="sm"
          onClick={() => {
            void navigator.clipboard?.writeText(link.url);
            setCopied(true);
          }}
        >
          <Icon name="copy" size="xs" />
          {copied ? "Copied" : "Copy link"}
        </Button>
      </div>
    </div>
  );
}

/** Keys the rep pastes from the connector, checked by Atlas before it keeps them; a refusal stays
 * in the drawer in the connector's own words, with the keys still there to fix. Once a key is good,
 * what the connector asks next is asked here before the drawer closes; left unanswered, the
 * connection stands and Manage asks it again. */
function PastedKey({
  c,
  how,
  onDone,
  onStepLeft,
}: {
  c: Connector;
  how: PastedKeys;
  onDone: (said: string) => void;
  onStepLeft?: () => void;
}) {
  const sources = useSources();
  const { values, setValues, busy, refusal, landed, ready, connect } = usePastedKeys(
    c,
    how,
    onDone,
    onStepLeft,
  );
  const answered = useReadAgainIfLeft(landed);
  if (landed?.kind === "messaging")
    return (
      <MessagingSetup
        setup={landed.setup}
        onDone={() => {
          answered();
          onDone(landed.said);
        }}
      />
    );
  if (landed?.kind === "asks" && how.asks?.length) {
    return (
      <ConnectorAsks
        asks={how.asks}
        answers={{}}
        guesses={landed.guesses}
        onSave={async (answers) => {
          await sources.saveAnswers(landed.id, answers);
          answered();
          onDone(landed.said);
        }}
      />
    );
  }
  return (
    <form
      autoComplete="off"
      onSubmit={(event) => void connect(event)}
      className="flex flex-col gap-2.5"
    >
      {how.fields.map((f) => (
        <TypedField
          key={f.id}
          field={f}
          value={values[f.id] ?? ""}
          onChange={(value) => setValues({ ...values, [f.id]: value })}
        />
      ))}
      {how.help && <p className="m-0 text-meta text-ink-2">{how.help}</p>}
      {how.link && (
        <div className="flex">
          <Button
            type="button"
            variant="ghost"
            size="sm"
            onClick={() => window.atlas.links.open(how.link ?? "")}
          >
            <Icon name="out" size="xs" />
            Open {possessive(c.name)} settings
          </Button>
        </div>
      )}
      {refusal && (
        <p role="alert" className="m-0 text-meta">
          {refusal}
        </p>
      )}
      <div className="flex">
        <Button
          keepWidth
          type="submit"
          variant="primary"
          disabled={!ready || busy}
          aria-busy={busy || undefined}
          aria-label={`Connect ${c.name} with key`}
        >
          {busy ? "Checking" : "Connect"}
          <Icon name="check" size="s" />
        </Button>
      </div>
    </form>
  );
}

/** A drawer closed after its key connected but before its answers were saved: the connectors and
 * the health line are read again, so the new connection shows. Call what it returns once they are
 * saved. */
function useReadAgainIfLeft(landed: LandedKey | null): () => void {
  const queries = useQueryClient();
  const saved = useRef(false);
  useEffect(() => {
    if (!landed) return;
    return () => {
      if (saved.current) return;
      for (const queryKey of [CONNECTORS_KEY, HEALTH_KEY])
        void queries.invalidateQueries({ queryKey });
    };
  }, [landed, queries]);
  return () => {
    saved.current = true;
  };
}
