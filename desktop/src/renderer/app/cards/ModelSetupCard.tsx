// Model setup card in a chat: one quiet row under Atlas's reply when a request needs an image,
// video or audio model that isn't configured yet, with 1-click reuse when a compatible key is
// already saved, OpenRouter by signing in for pictures, or an inline key window + link to
// Settings › Models.
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { type FormEvent, useId, useState } from "react";
import type { ModelCapability, ModelSetupCard } from "../../../contract/generated";
import { answerOf } from "../../api";
import { useKeepAskedCard } from "../../api/asked-cards";
import { AUDIO_KEY } from "../../api/audio";
import { useEngine } from "../../api/engine-context";
import { IMAGE_KEY, imageQuery, offeredSignIn } from "../../api/image";
import { VIDEO_KEY } from "../../api/video";
import { CardMainKey, CardProblem, CardStatePill } from "../../components/card-frame";
import { Icon, type IconName } from "../../components/icon";
import { Button } from "../../components/ui/button";
import { cn } from "../../lib/utils";
import { useNavigator } from "../../store/nav";
import { connectWords, useConnectOpenRouter } from "../connectors/ConnectOpenRouter";
import { useCardRequest } from "./use-card-request";
import { FIELD_LOOK } from "../../components/ui/field";

const CAPABILITY_ICON: Record<ModelCapability, IconName> = {
  image: "camera",
  video: "play",
  audio: "wave",
};

const CAPABILITY_KEY = {
  image: IMAGE_KEY,
  video: VIDEO_KEY,
  audio: AUDIO_KEY,
} as const;

const CAPABILITY_WORK: Record<ModelCapability, string> = {
  image: "image generation",
  video: "video watching",
  audio: "audio understanding",
};

export function ModelSetupCardInChat({ card }: { card: ModelSetupCard }) {
  const engine = useEngine();
  const queries = useQueryClient();
  const nav = useNavigator();
  const keep = useKeepAskedCard("model_setup");
  const { busy, problem, request } = useCardRequest();
  const fieldId = useId();
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [pickedId, setPickedId] = useState<string>("");
  const [key, setKey] = useState("");
  const [refused, setRefused] = useState<string | null>(null);

  const waiting = card.state === "waiting";
  const reusable = waiting ? (card.reusable_provider ?? null) : null;
  const providers = card.providers ?? [];
  const chosen = providers.find((each) => each.id === pickedId) ?? reusable ?? providers[0] ?? null;

  const { open: connect, connecting } = useConnectOpenRouter();
  const image = useQuery({
    ...imageQuery(engine),
    enabled: waiting && !reusable && card.capability === "image",
  }).data;
  const offered = waiting && !reusable && !image?.on_plan ? offeredSignIn(image) : null;

  const refreshCapability = () =>
    void queries.invalidateQueries({ queryKey: CAPABILITY_KEY[card.capability] });

  const submitKey = (providerId: string, pasted: string | null) =>
    request(async () => {
      const answer = await engine
        .once("model_setup_card.save_key", {
          card_id: card.id,
          provider: providerId,
          key: pasted,
        })
        .then(answerOf);
      setRefused(answer.refused ?? null);
      keep(answer.card);
      if (!answer.refused) {
        setKey("");
        setDrawerOpen(false);
        refreshCapability();
      }
    }, "Atlas couldn't save that key.");

  const onFormSubmit = (event: FormEvent) => {
    event.preventDefault();
    if (!chosen || !key.trim()) return;
    void submitKey(chosen.id, key.trim());
  };

  const notNow = () =>
    request(async () => {
      const answer = await engine
        .once("model_setup_card.not_now", { card_id: card.id })
        .then(answerOf);
      setDrawerOpen(false);
      setRefused(null);
      keep(answer.card);
    }, "Atlas couldn't take that.");

  const toggleKeys = () => {
    if (providers.length === 0) nav.go("settings", { tab: card.capability });
    else setDrawerOpen((open) => !open);
  };

  const title =
    card.state === "configured"
      ? `${card.name} ready`
      : card.state === "not_now"
        ? `${card.name} not set up`
        : card.name;
  const sub =
    card.state === "configured"
      ? card.configured_label
      : card.state === "not_now"
        ? "You can add one anytime in Settings › Models"
        : reusable
          ? `Your ${reusable.name} key already supports ${CAPABILITY_WORK[card.capability]}`
          : card.why;

  return (
    <section
      aria-label={title}
      data-model-setup-card={card.capability}
      className="flex w-full max-w-[560px] flex-col overflow-hidden rounded-[14px] bg-paper-2 text-body shadow-(--shadow-card)"
    >
      {/* Three keys leave too little room for the reason: they take a row of their own then. */}
      <div
        className={cn(
          "flex min-w-0 items-center gap-3 px-3.5 py-3",
          offered && "flex-wrap justify-end",
        )}
      >
        <div className={cn("flex min-w-0 items-center gap-3", offered ? "flex-auto" : "flex-1")}>
          <span
            aria-hidden="true"
            className={cn(
              "flex size-8 flex-none items-center justify-center rounded-paper",
              card.state === "configured"
                ? "bg-settled-soft text-settled"
                : "bg-paper text-ink-2 shadow-[inset_0_0_0_1px_var(--color-hair-2)]",
            )}
          >
            <Icon name={CAPABILITY_ICON[card.capability]} size="s" />
          </span>
          <div className="mr-2 flex min-w-0 flex-1 flex-col">
            <h3 className="m-0 truncate text-body font-medium text-ink" title={title}>
              {title}
            </h3>
            {sub && (
              <p className={cn("m-0 text-meta text-ink-3", !offered && "truncate")} title={sub}>
                {sub}
              </p>
            )}
          </div>
        </div>
        <span className="flex flex-none items-center gap-1.5">
          {waiting && (
            <>
              <Button size="sm" variant="ghost" disabled={busy} onClick={() => void notNow()}>
                Not now
              </Button>
              {reusable ? (
                <CardMainKey disabled={busy} onClick={() => void submitKey(reusable.id, null)}>
                  Use {reusable.name}
                </CardMainKey>
              ) : offered ? (
                <>
                  <Button size="sm" variant="quiet" disabled={busy} onClick={toggleKeys}>
                    {drawerOpen ? "Close" : "Paste a key"}
                  </Button>
                  <CardMainKey disabled={busy} onClick={connect}>
                    {connectWords(offered)}
                  </CardMainKey>
                </>
              ) : (
                <CardMainKey disabled={busy} onClick={toggleKeys}>
                  {drawerOpen ? "Close" : "Set up"}
                </CardMainKey>
              )}
            </>
          )}
          {card.state === "configured" && (
            <CardStatePill state={{ word: "Connected", tone: "success" }} />
          )}
          {card.state === "not_now" && <CardStatePill state={{ word: "Not now", tone: "quiet" }} />}
        </span>
      </div>

      {waiting && drawerOpen && chosen && (
        <form
          onSubmit={onFormSubmit}
          className="flex flex-col gap-2.5 border-t border-hair-2 bg-paper px-3.5 py-3"
        >
          <div className="flex flex-wrap items-center gap-1.5">
            {providers.map((provider) => {
              const selected = provider.id === chosen.id;
              return (
                <button
                  key={provider.id}
                  type="button"
                  data-raw="chip"
                  aria-pressed={selected}
                  disabled={busy}
                  onClick={() => {
                    setPickedId(provider.id);
                    setRefused(null);
                  }}
                  className={cn(
                    "inline-flex h-7 items-center rounded-full border px-3 text-faint font-medium transition-colors",
                    selected
                      ? "border-ink bg-ink text-paper-2"
                      : "border-hair bg-paper-2 text-ink-2 hover:bg-paper-3 hover:text-ink",
                  )}
                >
                  {provider.name}
                </button>
              );
            })}
          </div>
          <div className="flex items-center gap-2">
            <label htmlFor={fieldId} className="sr-only">
              {chosen.name} API key
            </label>
            <input
              id={fieldId}
              type="password"
              autoComplete="off"
              spellCheck={false}
              disabled={busy}
              placeholder={`Paste your ${chosen.name} API key`}
              value={key}
              onChange={(event) => {
                setKey(event.target.value);
                setRefused(null);
              }}
              className={`${FIELD_LOOK} h-8 min-w-0 flex-1 px-2.5 font-mono text-meta`}
            />
            <Button size="sm" variant="primary" type="submit" disabled={busy || !key.trim()}>
              Save &amp; continue
            </Button>
          </div>
          {(refused ?? problem) && <CardProblem>{refused ?? problem}</CardProblem>}
          <div className="flex flex-wrap items-center justify-between gap-2 text-faint text-ink-3">
            <span className="flex items-center gap-1.5">
              <Icon name="shield" size="xs" />
              Stored securely, never shown to Atlas
            </span>
            <Button
              type="button"
              variant="link"
              onClick={() => nav.go("settings", { tab: card.capability })}
            >
              Open Settings › Models
            </Button>
          </div>
        </form>
      )}
      {waiting && connecting}
    </section>
  );
}
