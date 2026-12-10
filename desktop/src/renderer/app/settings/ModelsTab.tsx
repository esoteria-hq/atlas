// Settings › Models: unified Language, Speech, Image, and (self-hosted) Embeddings configuration.
import { useState } from "react";
import { useSelfHosted } from "../../api/self-hosted";
import { DecisionPane } from "./ModelsDecisionPane";
import { EmbeddingsPane } from "./ModelsEmbeddingsPane";
import { ImagePane } from "./ModelsImagePane";
import { LanguagePane } from "./ModelsLanguagePane";
import { SpeechPane } from "./ModelsSpeechPane";
import { SettingsFrame } from "./SettingsFrame";
import { Segmented } from "./settings-parts";

export type ModelSubTab = "language" | "speech" | "image" | "decision" | "embeddings";

const BASE_TABS: readonly { value: ModelSubTab; label: string }[] = [
  { value: "language", label: "Language" },
  { value: "speech", label: "Speech" },
  { value: "image", label: "Image" },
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
      {current === "speech" && <SpeechPane />}
      {current === "image" && <ImagePane />}
      {current === "decision" && <DecisionPane />}
      {current === "embeddings" && <EmbeddingsPane />}
    </SettingsFrame>
  );
}
