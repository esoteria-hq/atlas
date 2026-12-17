// Settings › Search: where Atlas searches the web and reads pages. The free search (DuckDuckGo in
// Atlas's own browser, out of sight, with pages read by a plain request first) and the cloud
// providers the user turns on with a key of their own, each a provider card saying whether it
// searches, reads pages, or both. Set up opens the key sheet, whose Save the engine Tests with the
// provider before it keeps the key and picks the provider (`web_search.save_key`); Use picks one,
// Test asks again, Remove key forgets it. The key goes to the engine only through Save.
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import type {
  SubscriptionSearchView,
  WebKeyCheckView,
  WebProviderView,
  WebSearchChoice,
  WebSearchView,
} from "../../../contract/generated";
import { reason } from "../../../shared/engine-client";
import { answerOf } from "../../../shared/engine-answers";
import { useEngine } from "../../api/engine-context";
import { WEB_SEARCH, webSearchQuery } from "../../api/web-search";
import { toast } from "../../components/toast";
import { attempt } from "../../lib/attempt";
import { KeySheet } from "./key-sheet";
import { type KeyCheck, ProviderCard, ProviderList, type ProviderState } from "./provider-card";
import { SettingsFrame } from "./SettingsFrame";
import { Group, NOTE, NotReady } from "./settings-parts";

/** What a provider does, in the card's second line. */
export const doesWords = (provider: WebProviderView): string =>
  provider.does.includes("pages") ? "Search and page reading" : "Search only";

/** The card's state: in use, ready to use, unsupported, or waiting for a key. */
export function stateOf(provider: WebProviderView, shown: WebSearchView): ProviderState {
  const keyFrom = provider.key_from ?? undefined;
  if (provider.id === "free" && !shown.browser) {
    return { kind: "unsupported", said: "Atlas's browser isn't set up here." };
  }
  const keyFromProp = keyFrom !== undefined ? { keyFrom } : {};
  if (shown.in_use === provider.id) return { kind: "chosen", ...keyFromProp };
  if (provider.id === "free" || provider.key_from) return { kind: "ready", ...keyFromProp };
  return { kind: "setup" };
}

function subscriptionDetail(sub: SubscriptionSearchView): string {
  const backup = sub.backup
    ? `, with ${sub.backup === "claude" ? "Claude" : "ChatGPT"} backup`
    : "";
  return `Search only. Free with your plan${backup}. Pages are read the free way.`;
}

function subscriptionState(sub: SubscriptionSearchView, shown: WebSearchView): ProviderState {
  if (shown.in_use === "subscription") return { kind: "chosen" };
  if (sub.limited) {
    return {
      kind: "unsupported",
      said: "At its usage limit for now. Free search answers until it resets.",
    };
  }
  return { kind: "ready" };
}

export function SearchTab() {
  const engine = useEngine();
  const read = useQuery(webSearchQuery(engine));
  const queries = useQueryClient();
  const [busy, setBusy] = useState<string | null>(null);
  const [sheetId, setSheetId] = useState<string | null>(null);
  const shown = read.data;
  const sheet = shown?.providers.find((each) => each.id === sheetId) ?? null;
  const settle = (search: WebSearchView) => queries.setQueryData(WEB_SEARCH, search);
  const checked = (answer: WebKeyCheckView): KeyCheck => {
    settle(answer.search);
    return { works: answer.works, said: answer.said };
  };
  const choose = async (provider: WebSearchChoice) => {
    if (busy !== null) return;
    setBusy(provider);
    const chosen = await attempt(engine.once("web_search.choose", { provider }));
    if (chosen.ok) settle(answerOf(chosen.value));
    else toast(reason(chosen.error));
    setBusy(null);
  };
  const remove = async (provider: WebProviderView) => {
    if (busy !== null) return;
    setBusy(provider.id);
    const removed = await attempt(engine.once("web_search.remove_key", { provider: provider.id }));
    setBusy(null);
    if (!removed.ok) throw removed.error;
    settle(answerOf(removed.value));
  };
  const test = async (provider: WebProviderView) =>
    checked(answerOf(await engine.once("web_search.test_key", { provider: provider.id })));
  return (
    <SettingsFrame tab="search">
      {!shown ? (
        <NotReady failed={read.isError} onRetry={() => void read.refetch()} />
      ) : (
        <>
          <Group title="Web search">
            <ProviderList label="Web search providers">
              {shown.subscription && (
                <ProviderCard
                  key="subscription"
                  name={shown.subscription.label}
                  detail={subscriptionDetail(shown.subscription)}
                  cost="your-plan"
                  where={{
                    kind: "sent",
                    to: shown.subscription.name === "claude" ? "Claude" : "ChatGPT",
                  }}
                  state={subscriptionState(shown.subscription, shown)}
                  busy={busy !== null}
                  onUse={() => void choose("subscription")}
                  onSetup={() => undefined}
                />
              )}
              {shown.providers.map((provider) => (
                <ProviderCard
                  key={provider.id}
                  name={provider.name}
                  detail={`${doesWords(provider)}. ${provider.about}`}
                  cost={provider.id === "free" ? "free" : "your-key"}
                  where={{
                    kind: "sent",
                    to: provider.id === "free" ? "DuckDuckGo" : provider.name,
                  }}
                  state={stateOf(provider, shown)}
                  busy={busy !== null}
                  onUse={() => void choose(provider.id)}
                  onSetup={() => setSheetId(provider.id)}
                  onChange={provider.id === "free" ? undefined : () => setSheetId(provider.id)}
                  onTest={provider.id === "free" ? undefined : () => test(provider)}
                  onRemove={
                    provider.id === "free"
                      ? undefined
                      : () => void remove(provider).catch((error) => toast(reason(error)))
                  }
                />
              ))}
            </ProviderList>
          </Group>
          <p className={NOTE}>
            A page is read by the provider in use when it reads pages, else with a plain request
            that names Atlas and keeps to the site's robots.txt, and in Atlas's own browser only
            when the page needs one.
            {!shown.browser && " Atlas's browser isn't set up here, so the free search can't run."}
          </p>
        </>
      )}
      {sheet && (
        <KeySheet
          provider={sheet.name}
          does={`${sheet.about} Atlas sends your searches${
            sheet.does.includes("pages") ? " and the pages it reads" : ""
          } to ${sheet.name}, which bills your account.`}
          keysAt={sheet.keys_page ?? ""}
          saved={sheet.key_from === "key_file"}
          onSave={async (key) =>
            checked(answerOf(await engine.once("web_search.save_key", { provider: sheet.id, key })))
          }
          onTest={() => test(sheet)}
          onRemove={() => remove(sheet)}
          onClose={() => setSheetId(null)}
        />
      )}
    </SettingsFrame>
  );
}
