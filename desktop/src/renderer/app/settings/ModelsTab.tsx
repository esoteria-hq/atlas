// Settings › Models: unified Language, Speech, and Image model & provider configuration.
import { useState } from "react";
import { ImagePane } from "./ModelsImagePane";
import { LanguagePane } from "./ModelsLanguagePane";
import { SpeechPane } from "./ModelsSpeechPane";
import { SettingsFrame } from "./SettingsFrame";
import { Segmented } from "./settings-parts";

export type ModelSubTab = "language" | "speech" | "image";

const SUB_TABS: readonly { value: ModelSubTab; label: string }[] = [
  { value: "language", label: "Language" },
  { value: "speech", label: "Speech" },
  { value: "image", label: "Image" },
];

export function ModelsTab({ initialSub = "language" }: { initialSub?: ModelSubTab }) {
  const [sub, setSub] = useState<ModelSubTab>(initialSub);
  return (
    <SettingsFrame
      tab="model"
      action={
        <Segmented
          label="Model category"
          value={sub}
          options={SUB_TABS}
          size="sm"
          onChange={setSub}
        />
      }
    >
      {sub === "language" && <LanguagePane />}
      {sub === "speech" && <SpeechPane />}
      {sub === "image" && <ImagePane />}
    </SettingsFrame>
  );
}
