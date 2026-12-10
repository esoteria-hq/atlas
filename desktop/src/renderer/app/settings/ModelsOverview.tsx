// Settings › Models overview: one compact map of every model capability slot (Language, Image,
// Audio, Video, Background tasks, and Event filter) so opening any model tab shows what's unlocked.
import { useQuery } from "@tanstack/react-query";
import { audioQuery } from "../../api/audio";
import { useBringing } from "../../api/bringing";
import { useEngine } from "../../api/engine-context";
import { imageQuery } from "../../api/image";
import { modelKeyQuery } from "../../api/model-key";
import { speechQuery } from "../../api/speech";
import { videoQuery } from "../../api/video";
import { Button } from "../../components/ui/button";
import { cn } from "../../lib/utils";
import { useNavigator } from "../../store/nav";
import type { ModelSubTab } from "./ModelsTab";
import { StatusDot } from "./settings-parts";

interface CapabilityItem {
  id: string;
  name: string;
  detail: string;
  ready: boolean;
  actionLabel?: string;
  onAction?: () => void;
}

export function ModelsOverview({
  current,
  onPickSub,
}: {
  current: ModelSubTab;
  onPickSub: (sub: ModelSubTab) => void;
}) {
  const engine = useEngine();
  const navigator = useNavigator();
  const language = useQuery(modelKeyQuery(engine)).data;
  const image = useQuery(imageQuery(engine)).data;
  const audio = useQuery(audioQuery(engine)).data;
  const speech = useQuery(speechQuery(engine)).data;
  const video = useQuery(videoQuery(engine)).data;
  const bringing = useBringing().data;

  const languageReady = Boolean(language && language.use !== "needs-key");
  const imageActive = image?.models.find((m) => m.id === image.chosen) ?? null;
  const audioReady = Boolean(audio?.chosen || speech?.chosen);
  const videoReady = Boolean(video?.chosen);
  const backgroundActive = language?.background ?? null;
  const decision = bringing?.decision;
  const decisionDedicated = decision?.effective === "typesafe";

  const languageDetail = language?.subscription
    ? `${language.subscription.name === "claude" ? "Claude" : "ChatGPT"} plan`
    : language?.model
      ? language.model
      : languageReady
        ? "Connected"
        : "Not configured";

  const items: readonly CapabilityItem[] = [
    {
      id: "language",
      name: "Language & chat",
      detail: languageDetail,
      ready: languageReady,
      ...(current !== "language"
        ? { actionLabel: "Open", onAction: () => onPickSub("language") }
        : {}),
    },
    {
      id: "image",
      name: "Image generation",
      detail: imageActive
        ? `${imageActive.provider.name} · ${imageActive.model || imageActive.name}`
        : "Pictures in Chat & Make",
      ready: Boolean(imageActive),
      ...(!imageActive && current !== "image"
        ? { actionLabel: "Set up", onAction: () => onPickSub("image") }
        : {}),
    },
    {
      id: "audio",
      name: "Audio & speech",
      detail: audio?.chosen
        ? "Speech & audio listening ready"
        : speech?.chosen
          ? "Speech transcription ready"
          : "Meetings, dictation, listening",
      ready: audioReady,
      ...(!audioReady && current !== "audio"
        ? { actionLabel: "Set up", onAction: () => onPickSub("audio") }
        : {}),
    },
    {
      id: "video",
      name: "Video watching",
      detail: videoReady ? "Video understanding active" : "Watch & review clips",
      ready: videoReady,
      ...(!videoReady && current !== "video"
        ? { actionLabel: "Set up", onAction: () => onPickSub("video") }
        : {}),
    },
    {
      id: "background",
      name: "Background tasks",
      detail: backgroundActive
        ? `${backgroundActive.provider} · ${backgroundActive.model}`
        : "Using main model (optional)",
      ready: Boolean(backgroundActive),
      ...(!backgroundActive
        ? { actionLabel: "Customize", onAction: () => onPickSub("language") }
        : {}),
    },
    {
      id: "decision",
      name: "Event filter (Decision)",
      detail: decisionDedicated
        ? "TypeSafe Jev active"
        : decision?.effective === "llm"
          ? "Using main model"
          : "Off",
      ready: decisionDedicated,
      ...(!decisionDedicated
        ? {
            actionLabel: "Configure",
            onAction: () => navigator.go("settings", { tab: "bringing" }),
          }
        : {}),
    },
  ];

  const readyCount = items.filter((item) => item.ready).length;

  return (
    <section
      aria-label="Model capabilities overview"
      data-models-overview=""
      className="overflow-hidden rounded-sheet bg-paper-2 shadow-[inset_0_0_0_1px_var(--color-hair)]"
    >
      <div className="flex items-center justify-between gap-2 border-b border-hair-2 px-4 py-2.5">
        <span className="text-[11px] font-bold tracking-[0.03em] text-ink-3 uppercase">
          What&apos;s unlocked
        </span>
        <span className="text-faint text-ink-3 tabular-nums">
          {readyCount} of {items.length} configured
        </span>
      </div>
      <div className="grid grid-cols-1 sm:grid-cols-2">
        {items.map((item, index) => (
          <div
            key={item.id}
            className={cn(
              "flex items-center justify-between gap-3 border-b border-hair-2 px-4 py-2.5",
              index % 2 === 0 && "sm:border-r",
              index >= items.length - 2 && "sm:border-b-0",
              index === items.length - 1 && "border-b-0",
            )}
          >
            <div className="min-w-0">
              <p className="m-0 truncate text-meta font-medium text-ink">{item.name}</p>
              <p className="m-0 truncate text-faint text-ink-3">{item.detail}</p>
            </div>
            {item.ready ? (
              <StatusDot tone="ok">Ready</StatusDot>
            ) : item.onAction && item.actionLabel ? (
              <Button size="sm" variant="quiet" onClick={item.onAction}>
                {item.actionLabel}
              </Button>
            ) : (
              <StatusDot tone="muted">Inactive</StatusDot>
            )}
          </div>
        ))}
      </div>
    </section>
  );
}
