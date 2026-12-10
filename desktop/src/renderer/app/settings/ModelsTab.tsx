// Settings › Models: unified Language, Audio, Image, and Video model & provider configuration.
import { useState } from "react";
import { ImagePane } from "./ModelsImagePane";
import { LanguagePane } from "./ModelsLanguagePane";
import { SpeechPane } from "./ModelsSpeechPane";
import { VideoPane } from "./ModelsVideoPane";
import { SettingsFrame } from "./SettingsFrame";
import { Segmented } from "./settings-parts";

export type ModelSubTab = "language" | "audio" | "image" | "video";

const SUB_TABS: readonly { value: ModelSubTab; label: string }[] = [
  { value: "language", label: "Language" },
  { value: "audio", label: "Audio" },
  { value: "image", label: "Image" },
  { value: "video", label: "Video" },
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
      {sub === "audio" && <SpeechPane />}
      {sub === "image" && <ImagePane />}
      {sub === "video" && <VideoPane />}
    </SettingsFrame>
  );
}
