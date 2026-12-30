// A connector's consent window: what it is for and what Atlas does there, then its sign-in or key.
// Ported from old Atlas apps/desktop/src/renderer/views/atlas/ConnectorsSheet.tsx `ConsentSheet`.
import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import {
  type AdminLink,
  type Connector,
  connectorId,
  CONNECTORS_KEY,
  type HowItConnects,
  type PastedKeys,
  needsYou,
  type SignInCode,
  SignInNotConnected,
  signsInBuiltIn,
} from "../../api/connectors";
import { reason } from "../../api";
import { clearAccountCache } from "../../api/engine-account";
import { useEngine } from "../../api/engine-context";
import { HEALTH_KEY } from "../../api/health";
import { MAIL_ACCOUNT_KEY } from "../../api/mail";
import { useAccountView } from "../../api/plan";
import { useConnectorsApi } from "../../api/engine-connectors";
import { useRepZone } from "../../api/settings";
import { Modal } from "../../components/modal";
import { Icon } from "../../components/icon";
import { toast } from "../../components/toast";
import { Button } from "../../components/ui/button";
import { attempt } from "../../lib/attempt";
import { loginHint } from "../../lib/login-hint";
import { clockIn, dayOf } from "../../lib/day-clock";
import { weekdayDateOf } from "../../lib/time";
import { cap, possessive } from "../../lib/words";
import { useOffline } from "../../store/reach";
import { ConnectorAsks } from "./ConnectorAsks";
import { categoryName, connectorCategory } from "./connector-categories";
import {
  ConnectorMark,
  type Fact,
  FactRows,
  PanelGroup,
  SignInProblemNote,
  StatusWords,
} from "./connector-parts";
import { ConnectorSkills } from "./ConnectorSkills";
import { ALWAYS_ASKS, NOT_SWITCHED_ON } from "./connector-words";
import { AgreeKeys, noticeOf, NoticeWords, useRecipient } from "./data-notice";
import { MessagingSetup } from "./MessagingSetup";
import { OwnAppInstead, OwnAppSaved, OwnAppSetup } from "./OwnAppSetup";
import { OwnAppTokenInstead, OwnAppTokenSetup } from "./OwnAppTokenSetup";
import { SignInCodeShown } from "./SignInCodeShown";
import { TypedField } from "./TypedField";
import { type LandedKey, usePastedKeys } from "./usePastedKeys";
import { after } from "../../lib/timers";

const SIGN_IN_WAIT_MS = 60 * 60_000;
const STILL_WAITING_MS = 10 * 60_000;

export function useLanded(onDone: () => void) {
  const engine = useEngine();
  const queries = useQueryClient();
  return (said: string) => {
    toast(said);
    clearAccountCache(engine);
    for (const queryKey of [CONNECTORS_KEY, MAIL_ACCOUNT_KEY, HEALTH_KEY])
      void queries.invalidateQueries({ queryKey });
    onDone();
  };
}

export type SignInStage =
  { kind: "idle" } | { kind: "inBrowser" } | { kind: "code"; code: SignInCode };

const IDLE: SignInStage = { kind: "idle" };

export function useSignInWait() {
  const [stage, setStage] = useState<SignInStage>(IDLE);
  const [stillWaiting, setStillWaiting] = useState(false);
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
    const controller = new AbortController();
    const before = stop.current;
    stop.current = controller;
    before?.abort();
    setStillWaiting(false);
    let giveUp = after(SIGN_IN_WAIT_MS, () => controller.abort());
    const nudge = after(STILL_WAITING_MS, () => {
      if (stop.current === controller) setStillWaiting(true);
    });
    const shown = (code: SignInCode) => {
      if (stop.current !== controller) return;
      nudge();
      giveUp();
      giveUp = after(code.expiresAt - Date.now(), () => controller.abort());
      setStillWaiting(false);
      setStage({ kind: "code", code });
    };
    setStage({ kind: "inBrowser" });
    run(controller.signal, shown)
      .then(landed, (error: unknown) => {
        if (stop.current === controller) failed(controller.signal.aborted, error);
      })
      .finally(() => {
        nudge();
        giveUp();
        if (stop.current === controller) {
          setStillWaiting(false);
          setStage(IDLE);
        }
      });
  };
  return { stage, waiting: stage.kind !== "idle", stillWaiting, wait };
}

export function ConsentSheet({
  c,
  onDone,
  onClose,
  onStepLeft,
}: {
  c: Connector;
  onDone: () => void;
  onClose: () => void;
  onStepLeft: () => void;
}) {
  const offline = useOffline();
  const landed = useLanded(onDone);
  const verb = needsYou(c) ? "Reconnect" : "Connect";
  const account = useAccountView().data;
  const as = needsYou(c) ? undefined : loginHint({ connector: connectorId(c), account });
  const facts: Fact[] = [
    ["eye", "Reads", cap(c.reads)],
    ...(c.copy?.mayDraft ? [["doc", "When you ask", c.copy.mayDraft] as const] : []),
    ["lock", "Always asks", ALWAYS_ASKS],
  ];
  const lost =
    needsYou(c) && c.issue?.note
      ? `${cap(c.issue.note)}${c.issue.problem ? `: ${c.issue.problem}` : "."}`
      : "";
  const sub = needsYou(c) ? (
    <StatusWords status={{ words: "Needs reconnecting", health: "lost" }} className="text-meta" />
  ) : (
    <span className="text-meta text-ink-3">{categoryName(connectorCategory(c))}</span>
  );
  return (
    <Modal
      title={`${verb} ${c.name}`}
      mark={<ConnectorMark c={c} large />}
      sub={sub}
      onClose={onClose}
    >
      {noticeOf(c) ? (
        lost && <p className="m-0 text-body">{lost}</p>
      ) : (
        <p className="m-0 text-body">
          {lost && `${lost} `}
          {c.copy?.purpose || c.what}
        </p>
      )}
      {offline && (
        <p className="m-0 flex items-center gap-1.5 text-faint text-ink-3">
          <Icon name="globe" size="xs" /> Atlas hasn't answered yet. {verb} when it's back.
        </p>
      )}
      {c.status === "unavailable" || !c.connect ? (
        <p className="m-0 flex items-center gap-1.5 text-faint text-ink-3">
          <Icon name="info" size="xs" /> {c.issue?.note || NOT_SWITCHED_ON}
        </p>
      ) : (
        <ConnectFlow
          c={c}
          how={c.connect}
          onDone={landed}
          as={as}
          onStepLeft={onStepLeft}
          onBack={onClose}
        />
      )}
      <ConnectorSkills connectorId={connectorId(c)} connected={false} />
      {!noticeOf(c) && (
        <PanelGroup label="Information">
          <FactRows rows={facts} />
        </PanelGroup>
      )}
    </Modal>
  );
}

export function ConnectFlow({
  c,
  how,
  onDone,
  as,
  onStepLeft,
  onBack,
}: {
  c: Connector;
  how: HowItConnects;
  onDone: (said: string) => void;
  as?: string | undefined;
  onStepLeft?: (() => void) | undefined;
  /** Leaves without connecting: a notice's Not now. */
  onBack?: (() => void) | undefined;
}) {
  const offline = useOffline();
  // A sign-in Atlas couldn't start opens the key folded under it, the other way in.
  const [keyOpen, setKeyOpen] = useState(false);
  return (
    <fieldset disabled={offline} className="m-0 min-w-0 border-0 p-0">
      {how.kind === "signIn" ? (
        <div className="flex flex-col gap-4">
          <SignIn
            c={c}
            how={how}
            onDone={onDone}
            as={as}
            onRefused={() => setKeyOpen(true)}
            onBack={onBack}
          />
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
              <summary>Paste a key instead</summary>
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

function SignInWords({
  reads,
  never,
}: {
  reads?: string | null | undefined;
  never?: string | null | undefined;
}) {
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

/** Sign in in the user's browser: they sign in there, never here, and the window closes itself when
 * the connection lands. After an hour Atlas stops waiting and says so. What the sign-in asks
 * first (an app at the user's own address: that address, the connection's own filled in on
 * Reconnect) is typed here before the button does anything; Atlas refusing to start is said here,
 * with what was typed still there to fix. A connector with a notice (`data-notice.tsx`) says it
 * here, and only its Agree starts the sign-in. */
function SignIn({
  c,
  how,
  onDone,
  as,
  onRefused,
  onBack,
}: {
  c: Connector;
  how: Extract<HowItConnects, { kind: "signIn" }>;
  onDone: (said: string) => void;
  as?: string | undefined;
  /** Atlas refused to start the sign-in. */
  onRefused: () => void;
  onBack?: (() => void) | undefined;
}) {
  const notice = noticeOf(c);
  const recipient = useRecipient();
  const connectorsApi = useConnectorsApi();
  const queries = useQueryClient();
  const { stage, waiting, wait } = useSignInWait();
  const fields = how.fields ?? [];
  const [values, setValues] = useState<Record<string, string>>(() =>
    Object.fromEntries(
      fields.flatMap((f) => {
        const value = c.access?.answers?.[f.id] ?? f.value;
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
      (signal, shown) => connectorsApi.signInTo(c.id, signal, answers, as, shown),
      (account) => onDone(account ? `Connected as ${account}.` : "Connected."),
      (gaveUp, error) => {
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
      {!waiting && c.issue?.signInProblem && <SignInProblemNote problem={c.issue.signInProblem} />}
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
      {notice && <NoticeWords notice={notice} recipient={recipient} />}
      {stage.kind === "code" ? (
        <SignInCodeShown code={stage.code} provider={how.provider} />
      ) : stage.kind === "inBrowser" ? (
        <p className="m-0 text-meta text-ink-2">
          Finish signing in in your browser. Atlas opened {how.provider} in a new tab: you sign in
          there, never here, and Atlas never sees your password. {how.hint && `${how.hint} `}This
          panel closes by itself when the connection lands.
        </p>
      ) : notice ? (
        <AgreeKeys
          notice={notice}
          recipient={recipient}
          disabled={!ready}
          onAgree={signIn}
          onBack={onBack}
        />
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

function SendToAdmin({ c }: { c: Connector }) {
  const zone = useRepZone();
  const connectorsApi = useConnectorsApi();
  const [link, setLink] = useState<AdminLink | null>(null);
  const [busy, setBusy] = useState(false);
  const [copied, setCopied] = useState(false);
  const send = async () => {
    setBusy(true);
    const made = await attempt(connectorsApi.inviteAdmin(c.id));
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
        lands in your Atlas. It works once, until {weekdayDateOf(dayOf(link.expiresAt, zone))} at{" "}
        {clockIn(link.expiresAt, zone)}.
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

function PastedKey({
  c,
  how,
  onDone,
  onStepLeft,
}: {
  c: Connector;
  how: PastedKeys;
  onDone: (said: string) => void;
  onStepLeft?: (() => void) | undefined;
}) {
  const connectorsApi = useConnectorsApi();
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
          await connectorsApi.saveAnswers(landed.id, answers);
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
