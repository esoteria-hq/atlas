// Settings › Models: Language, Audio, Image, Video, and (self-hosted) Embeddings configuration.
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { audioQuery } from "../../api/audio";
import { useDecision } from "../../api/decision";
import { embeddingsQuery } from "../../api/embeddings";
import { useEngine } from "../../api/engine-context";
import { imageQuery } from "../../api/image";
import { modelKeyQuery } from "../../api/model-key";
import { useSelfHosted } from "../../api/self-hosted";
import { speechQuery } from "../../api/speech";
import { videoQuery } from "../../api/video";
import { cn } from "../../lib/utils";
import { DecisionPane } from "./ModelsDecisionPane";
import { EmbeddingsPane } from "./ModelsEmbeddingsPane";
import { ImagePane } from "./ModelsImagePane";
import { LanguagePane } from "./ModelsLanguagePane";
import { ModelsOverview } from "./ModelsOverview";
import { SpeechPane } from "./ModelsSpeechPane";
import { VideoPane } from "./ModelsVideoPane";
import { SettingsFrame } from "./SettingsFrame";
import { Segmented } from "./settings-parts";

export type ModelSubTab = "language" | "audio" | "image" | "video" | "decision" | "embeddings";

const BASE_TABS: readonly { value: ModelSubTab; label: string }[] = [
  { value: "language", label: "Language" },
  { value: "audio", label: "Audio" },
  { value: "image", label: "Image" },
  { value: "video", label: "Video" },
  { value: "decision", label: "Decision" },
];

const SELF_HOSTED_TABS: readonly { value: ModelSubTab; label: string }[] = [
  ...BASE_TABS,
  { value: "embeddings", label: "Embeddings" },
];

function TabLabel({ label, ready }: { label: string; ready: boolean }) {
  return (
    <span className="inline-flex items-center gap-1.5">
      <span
        aria-hidden="true"
        className={cn("size-1.5 rounded-full", ready ? "bg-settled" : "bg-ink-4 opacity-50")}
      />
      <span>{label}</span>
    </span>
  );
}

export function ModelsTab({ initialSub = "language" }: { initialSub?: ModelSubTab }) {
  const engine = useEngine();
  const selfHosted = useSelfHosted();
  const [sub, setSub] = useState<ModelSubTab>(
    !selfHosted && initialSub === "embeddings" ? "language" : initialSub,
  );
  const language = useQuery(modelKeyQuery(engine)).data;
  const audio = useQuery(audioQuery(engine)).data;
  const speech = useQuery(speechQuery(engine)).data;
  const image = useQuery(imageQuery(engine)).data;
  const video = useQuery(videoQuery(engine)).data;
  const decision = useDecision().data;
  const embeddings = useQuery({ ...embeddingsQuery(engine), enabled: selfHosted }).data;

  const readyByTab: Record<ModelSubTab, boolean> = {
    language: Boolean(language && language.use !== "needs-key"),
    audio: Boolean(audio?.chosen || speech?.chosen),
    image: Boolean(image?.chosen),
    video: Boolean(video?.chosen),
    decision: Boolean(decision && decision.mode !== "none"),
    embeddings: Boolean(embeddings?.chosen),
  };

  const base = selfHosted ? SELF_HOSTED_TABS : BASE_TABS;
  const options = base.map((item) => ({
    value: item.value,
    label: <TabLabel label={item.label} ready={readyByTab[item.value]} />,
  }));
  const current = !selfHosted && sub === "embeddings" ? "language" : sub;
  return (
    <SettingsFrame
      tab="model"
      action={
        <Segmented
          label="Model category"
          value={current}
          options={options}
          size="sm"
          onChange={setSub}
        />
      }
    >
      <ModelsOverview current={current} onPickSub={setSub} />
      {current === "language" && <LanguagePane />}
      {current === "audio" && <SpeechPane />}
      {current === "image" && <ImagePane />}
      {current === "video" && <VideoPane />}
      {current === "decision" && <DecisionPane />}
      {current === "embeddings" && <EmbeddingsPane />}
    </SettingsFrame>
  );
}
