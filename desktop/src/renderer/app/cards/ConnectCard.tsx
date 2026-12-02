// The Connect card in a chat (GLOSSARY: Connect card;
// docs/adr/2026-10-22-a-connect-card-is-a-row-under-the-answer.md): Atlas's offer to connect the app
// that would do the user's request, or do it clearly better, under its answer: the app's
// mark, its name with its shelf and what Atlas reads there, and Connect (no Not now: the user's next
// message answers it, as every chat card): the app's sign-in started from here, in the browser, as
// Grok Bot's connect card is the ask (the user, 2026-11-06); an app that asks something first (an
// address, a note before its sign-in, an admin) opens its own steps on Connectors, as its tile. An
// offer, never "Stuck", with no Grow/Save/Answer tag. It is one row in every state, as Grok Bot's
// connect card is (its row is 76 px; the user, 2026-11-06): no head line, rule or footer. While the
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
import type { ConnectCard } from "../../../contract/generated";
import { useCustomMcp, useMcpCatalog } from "../../api/custom-mcp";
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
  CardSub,
  type SettledLine,
} from "../../components/card-frame";
import { McpSetup } from "../connectors/McpSetup";
import type { McpSetupTarget } from "../connectors/use-mcp-setup";
import { Icon } from "../../components/icon";
import { useSaid } from "../../components/say";
import { Button } from "../../components/ui/button";
import { ConnectorMark } from "../connectors/connector-parts";
import { ADD_ACCOUNT } from "../connectors/ConnectorsPage";
import { useNavigator } from "../../store/nav";
import { useCardRequest } from "./use-card-request";
import { useSignInHere } from "./use-sign-in-here";

/** One Connect card in a chat: the row, or the card asking for its app's key. */
export function ConnectCardInChat({ card }: { card: ConnectCard }) {
  return card.key_help ? <KeyCard card={card} /> : <ConnectCardView card={card} />;
}

/** "akash@esoteria.ai · Esoteria": an account and its workspace, either alone when one is all. */
const both = (account: string, workspace: string) =>
  [account, workspace].filter(Boolean).join(" · ");

/** What the row says: its line, and the smaller words under it. */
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
  // A card naming the account the work needs is for another account of an app already there.
  const another = !!(card.target_account || card.target_workspace);
  // A card asked by a server's address opens that server's setup here, over the chat: its
  // catalog entry's, or Add custom MCP filled in. A card asking to reconnect a lost custom
  // connection opens that connection on Connectors, and one for a server already saved opens it
  // there too, so Connect waits for the custom connections rather than add a second.
  const [setup, setSetup] = useState<McpSetupTarget | null>(null);
  const catalog = useMcpCatalog();
  const custom = useCustomMcp();
  const signIn = useSignInHere(card.connector, card.name);
  const readingSaved = !!card.server_url && !card.connection_id && !custom.data;
  const connect = () => {
    if (!card.server_url && !another && signIn.start()) return;
    if (!card.server_url)
      return nav.go("connectors", { id: card.connector, tab: another ? ADD_ACCOUNT : undefined });
    if (card.connection_id) return nav.go("connectors", { id: card.connection_id });
    if (!custom.data) return;
    const url = card.server_url;
    const saved = custom.data.connections.find((each) => each.url === url);
    if (saved) return nav.go("connectors", { id: saved.id });
    const preset = catalog.data?.presets.find((each) => each.url === url);
    setSetup(
      preset
        ? { kind: "new-preset", preset }
        : { kind: "new-custom", server: { url, name: new URL(url).host } },
    );
  };
  // Its keys can be said over Atlas's window, as on every card (ESO-101).
  useSaid(
    card.state === "waiting"
      ? [
          {
            words: another ? "Add account" : "Connect",
            run: connect,
            effect: "goes",
            doing: "Opening Connectors",
          },
        ]
      : [],
  );
  // While its sign-in is open in the browser the row says so where its words were, and Reopen
  // brings the sign-in page back, as Grok Bot's "Waiting for <app>" row does.
  const signingIn = card.state === "waiting" && signIn.waiting;
  const label = signingIn ? `Waiting for ${card.name}` : line;
  // Asking, it is Grok Bot's row (the user, 2026-11-06): the app's name, then its shelf and what
  // Atlas reads there ("CRM · deals, contacts and activity"), then Connect; no Not now, since the
  // user's next message answers it as it does every chat card. A card for another account, or a
  // sign-in that missed it, says which.
  const asking = card.state === "waiting" && !card.missed_account && !another;
  const name = asking ? card.name : label;
  const words = signingIn
    ? [`Sign in to ${card.name} in your browser.`, signIn.hint].filter(Boolean).join(" ")
    : asking
      ? signIn.about
      : under;
  return (
    // As wide as what it holds, its keys just after its name (the user, 2026-11-06), never wider
    // than the chat.
    <div className="flex flex-col items-start gap-1.5">
      <section
        aria-label={label}
        className="flex max-w-full min-w-0 items-center gap-3 rounded-[10px] bg-paper-2 px-3 py-2.5 text-body shadow-(--shadow-edge)"
      >
        <ConnectorMark
          c={{
            id: card.connector,
            connector: card.connector,
            monogram: card.name.slice(0, 2).toUpperCase(),
          }}
          small
        />
        <div className="mr-3 flex min-w-0 flex-col">
          <h3 className="m-0 truncate text-body font-medium text-ink" title={name}>
            {name}
          </h3>
          {words && (
            // One line however narrow the chat: cut short, its whole words on hover. Waiting on the
            // sign-in, it breathes a few times and holds (`.working`), never a spinner: Atlas waits on
            // the user there, it isn't busy.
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
          {card.state === "waiting" && !signingIn && (
            <CardMainKey onClick={connect} disabled={readingSaved}>
              {another ? "Add account" : "Connect"}
            </CardMainKey>
          )}
          {signingIn && (
            <Button size="sm" variant="quiet" onClick={() => void signIn.start()}>
              Reopen
            </Button>
          )}
          {card.state === "connected" && (
            // The name line already says it connected.
            <Icon name="check" size="s" className="text-done" />
          )}
        </span>
      </section>
      {setup && <McpSetup target={setup} onClose={() => setSetup(null)} />}
    </div>
  );
}

/** What a key card shrinks to once answered: Saved, or put off with Not now. */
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

/** The card for an app that connects with only a key: where to find it, one masked field, and
 * Save (`connect_card.save_key`), which saves it where the Connectors page keeps it; the key goes
 * only to the engine, never to Atlas's model. A refused key says why and the card stays open. */
function KeyCard({ card }: { card: ConnectCard }) {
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
    void request(async () => {
      const answer = await engine
        .once("connect_card.save_key", { card_id: card.id, key })
        .then(answerOf);
      setRefused(answer.refused);
      if (!answer.refused) setKey("");
      keep(answer.card);
    }, "Atlas couldn't save that key.");
  };
  const notNow = () =>
    request(async () => {
      keep((await engine.once("connect_card.not_now", { card_id: card.id }).then(answerOf)).card);
    }, "Atlas couldn't take that.");
  // A key from another account than the one the work needs: the card says which and asks again.
  const missed = card.missed_account
    ? `That key is for ${both(card.missed_account, card.missed_workspace ?? "")}, not ${target}.`
    : null;
  return (
    <CardFrame label={heading} settled={keySettled(card)}>
      <form className="flex flex-col gap-3" onSubmit={save}>
        <CardHead icon="key" source={card.name} kind="API key" />
        <div className="flex flex-col gap-1">
          <CardHeading>{heading}</CardHeading>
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
            <Button size="sm" variant="ghost" disabled={busy} onClick={() => void notNow()}>
              Not now
            </Button>
            <CardMainKey type="submit" disabled={busy || !key.trim()}>
              Save
            </CardMainKey>
          </CardFoot>
        )}
      </form>
    </CardFrame>
  );
}
