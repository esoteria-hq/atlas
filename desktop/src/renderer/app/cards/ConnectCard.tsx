// The Connect card in a chat (docs/adr/2026-10-22-a-connect-card-is-a-row-under-the-answer.md):
// Atlas's offer to connect the app
// that would do the user's request, or do it clearly better, under its answer: the app's
// mark, its name with its shelf and what Atlas reads there, and Connect (no Not now: the user's next
// message answers it, as every chat card): the app's sign-in started from here, in the browser, so
// the card is the ask (the user, 2026-11-06); an app that asks something first (an
// address, a note before its sign-in, an admin) opens its own steps on Connectors, as its tile. An
// offer, never "Stuck", with no Grow/Save/Answer tag. It is one row in every state
// (the user, 2026-11-06): no head line, rule or footer. While the
// sign-in is open in the browser the row reads "Waiting for <app>" with Reopen. Connecting it is the
// user's reply and Atlas carries on; settled, the same row says which account and workspace answered
// it (`connected_account`, `connected_workspace`) or that the app isn't connected, without a Connect
// key. One naming the account or
// workspace the work needs (`target_account`, `target_workspace`) is for another account of an app
// already there: Add account opens its Manage on Add another account, and while it waits a sign-in
// that misses it reads "Connected <that account>" (`missed_account`), asking again. It is one of
// the reply's asked cards (`AskedCards.tsx`). For an app that connects with only a key
// (`key_help`), the card asks for the key itself in the card frame (`KeyCard`).
import { answerOf } from "../../api";
import { useId, useState, type FormEvent } from "react";
import type { CompanionOffer, ConnectCard } from "../../../contract/generated";
import { customLost, useCustomMcp, useMcpCatalog } from "../../api/custom-mcp";
import { useKeepAskedCard } from "../../api/asked-cards";
import { cn } from "../../lib/utils";
import { useEngine } from "../../api/engine-context";
import {
  CardFoot,
  CardFrame,
  CardHead,
  CardHeading,
  CardMainKey,
  CardProblem,
  CardStatePill,
  CardSub,
  type SettledLine,
} from "../../components/card-frame";
import { categoryName, presetCategory } from "../connectors/connector-categories";
import { McpSetup } from "../connectors/McpSetup";
import type { McpSetupTarget } from "../connectors/use-mcp-setup";
import { Icon } from "../../components/icon";
import { useSaid } from "../../components/say";
import { Button } from "../../components/ui/button";
import { ConnectorMark, SignInProblemNote } from "../connectors/connector-parts";
import { SignInCodeShown } from "../connectors/SignInCodeShown";
import { ADD_ACCOUNT } from "../../api/connectors";
import { useNavigator } from "../../store/nav";
import { useCardRequest } from "./use-card-request";
import { NoticeDrawer } from "../connectors/data-notice";
import { useSignInHere } from "./use-sign-in-here";

export function ConnectCardInChat({ card }: { card: ConnectCard }) {
  return card.key_help ? <KeyCard card={card} /> : <ConnectCardView card={card} />;
}

const both = (account: string, workspace: string) =>
  [account, workspace].filter(Boolean).join(" · ");

function serverHost(url: string, fallback: string): string {
  try {
    return new URL(url).host || fallback;
  } catch {
    return fallback;
  }
}

function reconnectWhy(why: string): string {
  const trimmed = why.trim().replace(/\.+$/, "");
  if (!trimmed) return "Sign in again so Atlas can keep going.";
  if (/^sign in again\b/i.test(trimmed)) return `${trimmed}.`;
  if (/^[a-z]/.test(trimmed)) return `Sign in again ${trimmed}.`;
  return `${trimmed}.`;
}

function said(card: ConnectCard): [line: string, under: string] {
  const target = both(card.target_account ?? "", card.target_workspace ?? "");
  switch (card.state) {
    case "waiting":
      if (card.missed_account)
        return [
          `Connected ${both(card.missed_account, card.missed_workspace ?? "")}`,
          `That isn't ${target}. Add the account that is.`,
        ];
      return [target ? `Connect ${card.name} · ${target}` : `Connect ${card.name}`, card.why];
    case "connected":
      return [
        `${card.name} connected`,
        both(card.connected_account ?? "", card.connected_workspace ?? ""),
      ];
    case "not_now":
      return [`${card.name} not connected`, ""];
  }
}

function ConnectCardView({ card }: { card: ConnectCard }) {
  const nav = useNavigator();
  const [line, under] = said(card);
  const another = !!(card.target_account || card.target_workspace);
  const isReconnect = !!card.reconnect || !!card.connection_id;
  const [setup, setSetup] = useState<McpSetupTarget | null>(null);
  const [copiedUrl, setCopiedUrl] = useState<string | null>(null);
  const catalog = useMcpCatalog();
  const custom = useCustomMcp();
  const signIn = useSignInHere(card.connector, card.name);
  const savedMcp = card.connection_id
    ? custom.data?.connections.find((each) => each.id === card.connection_id)
    : undefined;
  const preset = card.server_url
    ? catalog.data?.presets.find((each) => each.url === card.server_url)
    : savedMcp?.preset_id
      ? catalog.data?.presets.find((each) => each.id === savedMcp.preset_id)
      : undefined;
  const readingSaved =
    (!!card.server_url || !!card.connection_id) &&
    ((!custom.data && !custom.isError) || (!!card.server_url && !catalog.data && !catalog.isError));
  const waitingConnectors = !card.server_url && !card.connection_id && !another && signIn.loading;
  const asking = card.state === "waiting" && !card.missed_account && !another;
  const reconnecting = asking && isReconnect;
  const mainAction = reconnecting ? "Sign in again" : another ? "Add account" : "Connect";
  const connect = () => {
    if (readingSaved || waitingConnectors) return;
    if (card.connection_id) {
      if (savedMcp) {
        return setSetup({ kind: "existing", connection: savedMcp, mode: "reconnect" });
      }
      return nav.go("connectors", { id: card.connection_id });
    }
    if (!card.server_url) {
      if (!another && signIn.start()) return;
      return nav.go("connectors", { id: card.connector, ...(another ? { tab: ADD_ACCOUNT } : {}) });
    }
    if (!custom.data) return;
    const url = card.server_url;
    const saved = custom.data.connections.find((each) => each.url === url);
    if (saved) {
      return customLost(saved)
        ? setSetup({ kind: "existing", connection: saved, mode: "reconnect" })
        : nav.go("connectors", { id: saved.id });
    }
    setSetup(
      preset
        ? { kind: "new-preset", preset }
        : { kind: "new-custom", server: { url, name: serverHost(url, card.name || url) } },
    );
  };
  useSaid(
    card.state === "waiting" && !signIn.keyFallback
      ? [
          {
            words: mainAction,
            run: connect,
            effect: "goes",
            doing:
              !card.server_url && !card.connection_id && !another && signIn.here
                ? reconnecting
                  ? `Signing in to ${card.name}`
                  : `Connecting ${card.name}`
                : "Opening Connectors",
          },
        ]
      : [],
  );
  if (signIn.keyFallback)
    return (
      <KeyCard
        card={{
          ...card,
          key_help: {
            words: signIn.keyFallback.keys.help ?? "",
            link: signIn.keyFallback.keys.link ?? "",
          },
        }}
        note={signIn.keyFallback.message}
      />
    );
  const signingIn = card.state === "waiting" && signIn.waiting;
  const needsSignIn = reconnecting && !signingIn;
  const copied = !!signIn.url && copiedUrl === signIn.url;
  const label = signingIn
    ? `Waiting for ${card.name}`
    : needsSignIn
      ? `Sign in again to ${card.name}`
      : line;
  const name = asking ? card.name : label;
  const words = signingIn
    ? signIn.code
      ? `Type the code below on ${card.name}.`
      : signIn.stillWaiting
        ? "Still signing in? Finish in your browser, copy the link, or try again."
        : [`Sign in to ${card.name} in your browser.`, signIn.hint].filter(Boolean).join(" ")
    : reconnecting
      ? savedMcp?.problem || signIn.problem?.text || signIn.lostProblem || reconnectWhy(card.why)
      : asking
        ? preset
          ? [categoryName(presetCategory(preset)), preset.about].filter(Boolean).join(" · ")
          : signIn.about
        : under;
  return (
    <div className="flex flex-col items-start gap-1.5">
      <section
        aria-label={label}
        className="flex max-w-full min-w-0 items-center gap-3 rounded-[14px] border border-hair bg-paper-2 px-3.5 py-3 text-body shadow-(--shadow-card)"
      >
        <ConnectorMark
          c={{
            id: preset?.service_id ?? card.connector,
            monogram: card.name.slice(0, 2).toUpperCase(),
          }}
          small
        />
        <div className="mr-3 flex min-w-0 flex-col gap-0.5">
          <div className="flex min-w-0 items-center gap-2">
            <h3 className="m-0 min-w-0 truncate text-body font-medium text-ink" title={name}>
              {name}
            </h3>
            {needsSignIn && <CardStatePill state={{ word: "Needs sign-in", tone: "failure" }} />}
          </div>
          {words && (
            <p
              role={signingIn ? "status" : undefined}
              className={cn("m-0 truncate text-meta text-ink-3", signingIn && "working")}
              title={words}
            >
              {words}
            </p>
          )}
        </div>
        <span className="flex flex-none items-center gap-1.5">
          {card.state === "waiting" &&
            !signingIn &&
            !another &&
            !card.server_url &&
            !card.connection_id &&
            signIn.regionField && (
              <select
                aria-label={signIn.regionField.label}
                value={signIn.selectedRegion}
                disabled={readingSaved || waitingConnectors}
                onChange={(e) => signIn.setSelectedRegion(e.target.value)}
                className="h-[30px] rounded-[6px] border border-hair bg-paper px-2 text-meta text-ink outline-none focus-visible:outline-2 focus-visible:outline-ink"
              >
                {signIn.regionField.choices.map((choice) => (
                  <option key={choice.value} value={choice.value}>
                    {choice.label}
                  </option>
                ))}
              </select>
            )}
          {card.state === "waiting" && !signingIn && (
            <CardMainKey onClick={connect} disabled={readingSaved || waitingConnectors}>
              {mainAction}
            </CardMainKey>
          )}
          {signingIn && (
            <>
              <CardStatePill state={{ word: "Waiting", tone: "working" }} />
              {!signIn.code && (
                <>
                  <Button size="sm" variant="quiet" onClick={signIn.reopen}>
                    Reopen
                  </Button>
                  {signIn.copyLink && (
                    <Button
                      size="sm"
                      variant="quiet"
                      onClick={() => {
                        signIn.copyLink?.();
                        setCopiedUrl(signIn.url);
                      }}
                    >
                      {copied ? "Copied" : "Copy link"}
                    </Button>
                  )}
                  {signIn.stillWaiting && (
                    <Button size="sm" variant="quiet" onClick={signIn.reopen}>
                      Try again
                    </Button>
                  )}
                </>
              )}
            </>
          )}
          {card.state === "connected" && (
            <CardStatePill state={{ word: "Connected", tone: "success" }} />
          )}
        </span>
      </section>
      {signingIn && signIn.code && (
        <div className="w-full max-w-[420px] rounded-[14px] border border-hair bg-paper-2 p-3.5 shadow-(--shadow-card)">
          <SignInCodeShown code={signIn.code} provider={card.name} />
        </div>
      )}
      {card.state === "waiting" && !signingIn && signIn.problem && (
        <SignInProblemNote problem={signIn.problem} />
      )}
      {card.state === "connected" && (card.companions?.length ?? 0) > 0 && (
        <CompanionBar
          companions={card.companions ?? []}
          onOpen={(id) => nav.go("connectors", { id })}
        />
      )}
      {setup && <McpSetup target={setup} onClose={() => setSetup(null)} />}
      {signIn.asking && (
        <NoticeDrawer c={signIn.asking} onAgree={signIn.agree} onBack={signIn.back} />
      )}
    </div>
  );
}

function CompanionBar({
  companions,
  onOpen,
}: {
  companions: CompanionOffer[];
  onOpen: (id: string) => void;
}) {
  if (companions.length === 0) return null;
  return (
    <div className="flex flex-wrap items-center gap-1.5 px-1 text-faint text-ink-3">
      <span>Pairs with</span>
      {companions.map((companion) => (
        <Button
          key={companion.id}
          size="sm"
          variant="quiet"
          title={companion.about || undefined}
          aria-label={`Connect ${companion.name}`}
          onClick={() => onOpen(companion.id)}
        >
          {companion.name}
        </Button>
      ))}
    </div>
  );
}

function keySettled(card: ConnectCard): SettledLine | null {
  if (card.state === "connected")
    return {
      icon: "key",
      source: card.name,
      outcome: "Saved",
      tone: "success",
      detail: "Saved securely and kept private",
    };
  if (card.state === "not_now")
    return { icon: "key", source: card.name, outcome: "Not now", tone: "quiet" };
  return null;
}

function KeyCard({ card, note }: { card: ConnectCard; note?: string | null }) {
  const nav = useNavigator();
  const engine = useEngine();
  const keep = useKeepAskedCard("connect");
  const fieldId = useId();
  const [key, setKey] = useState("");
  const [refused, setRefused] = useState<string | null>(null);
  const { busy, problem, request } = useCardRequest();
  const heading = `${card.name} API key`;
  const waiting = card.state === "waiting";
  const target = both(card.target_account ?? "", card.target_workspace ?? "");
  const save = (event: FormEvent) => {
    event.preventDefault();
    if (busy || !key.trim()) return;
    setRefused(null);
    void request(async () => {
      const answer = await engine
        .once("connect_card.save_key", { card_id: card.id, key })
        .then(answerOf);
      setRefused(answer.refused);
      if (!answer.refused) setKey("");
      keep(answer.card);
    }, "Atlas couldn't save that key.");
  };
  const notNow = () => {
    setRefused(null);
    return request(async () => {
      keep((await engine.once("connect_card.not_now", { card_id: card.id }).then(answerOf)).card);
    }, "Atlas couldn't take that.");
  };
  const missed = card.missed_account
    ? `That key is for ${both(card.missed_account, card.missed_workspace ?? "")}, not ${target}.`
    : null;
  return (
    <div className="flex flex-col items-start gap-1.5">
      <CardFrame label={heading} compact settled={keySettled(card)}>
        <form className="flex flex-col gap-2.5" onSubmit={save}>
          <CardHead
            icon="key"
            source={card.name}
            kind="API key"
            tag={
              card.reconnect && waiting ? (
                <CardStatePill state={{ word: "Needs sign-in", tone: "failure" }} />
              ) : undefined
            }
          />
          <div className="flex flex-col gap-1">
            <CardHeading>{heading}</CardHeading>
            {note && waiting && <CardProblem>{note}</CardProblem>}
            {card.key_help && <CardSub>{card.key_help.words}</CardSub>}
          </div>
          <label htmlFor={fieldId} className="sr-only">
            {heading}
          </label>
          <input
            id={fieldId}
            className="rounded-inset border border-hair bg-paper px-3 py-2 text-body text-ink outline-none focus-visible:ring-2 focus-visible:ring-ink/30"
            type="password"
            autoComplete="off"
            spellCheck={false}
            placeholder={
              card.reconnect && waiting
                ? `Paste a fresh ${card.name} API key`
                : `Paste your ${heading}`
            }
            value={key}
            disabled={busy || !waiting}
            onChange={(event) => setKey(event.target.value)}
          />
          {(refused ?? missed ?? problem) && (
            <CardProblem>{refused ?? missed ?? problem}</CardProblem>
          )}
          {waiting && (
            <CardFoot
              menu={
                <span className="flex items-center gap-1.5 text-meta text-ink-3">
                  <Icon name="shield" size="s" />
                  Stored securely, never shown to Atlas
                </span>
              }
            >
              <Button
                type="button"
                size="sm"
                variant="ghost"
                disabled={busy}
                onClick={() => void notNow()}
              >
                Not now
              </Button>
              <CardMainKey type="submit" disabled={busy || !key.trim()}>
                Save
              </CardMainKey>
            </CardFoot>
          )}
        </form>
      </CardFrame>
      {card.state === "connected" && (card.companions?.length ?? 0) > 0 && (
        <CompanionBar
          companions={card.companions ?? []}
          onOpen={(id) => nav.go("connectors", { id })}
        />
      )}
    </div>
  );
}
