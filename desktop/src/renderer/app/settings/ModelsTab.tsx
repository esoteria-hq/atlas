// Settings › Models: unified Language, Speech, and Image model & provider configuration.
import { useState } from "react";
import { ImagePane } from "./ModelsImagePane";
import { LanguagePane } from "./ModelsLanguagePane";
import { SpeechPane } from "./ModelsSpeechPane";
import { SettingsFrame } from "./SettingsPage";
import { Segmented } from "./settings-parts";

export type ModelSubTab = "language" | "speech" | "image";

export const CUSTOM_VALUE = "__custom__";

export const MODEL_INPUT =
  "w-full min-w-0 rounded-paper bg-paper-2 px-2.5 py-1.5 text-meta text-ink shadow-[inset_0_0_0_1px_var(--color-hair)] outline-none placeholder:text-ink-3 focus-visible:shadow-[inset_0_0_0_1.5px_var(--color-ink)] disabled:opacity-60";

export const MODEL_SELECT =
  "w-full min-w-0 cursor-pointer rounded-paper bg-paper-2 px-2.5 py-1.5 text-meta text-ink shadow-[inset_0_0_0_1px_var(--color-hair)] outline-none focus-visible:shadow-[inset_0_0_0_1.5px_var(--color-ink)] disabled:opacity-60";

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
