// Settings › Models: Language, Audio, Image, Video, and (self-hosted) Embeddings configuration.
import { useState } from "react";
import { useSelfHosted } from "../../api/self-hosted";
import { DecisionPane } from "./ModelsDecisionPane";
import { EmbeddingsPane } from "./ModelsEmbeddingsPane";
import { ImagePane } from "./ModelsImagePane";
import { LanguagePane } from "./ModelsLanguagePane";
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

export function ModelsTab({ initialSub = "language" }: { initialSub?: ModelSubTab }) {
  const selfHosted = useSelfHosted();
  const [sub, setSub] = useState<ModelSubTab>(
    !selfHosted && initialSub === "embeddings" ? "language" : initialSub,
  );
  const options = selfHosted ? SELF_HOSTED_TABS : BASE_TABS;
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
      {current === "language" && <LanguagePane />}
      {current === "audio" && <SpeechPane />}
      {current === "image" && <ImagePane />}
      {current === "video" && <VideoPane />}
      {current === "decision" && <DecisionPane />}
      {current === "embeddings" && <EmbeddingsPane />}
    </SettingsFrame>
  );
}
