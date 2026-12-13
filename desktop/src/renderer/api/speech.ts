// Settings › Speech's read: every model Atlas can hear the user with, each local one's download and
// each cloud provider's key, never the key itself (`speech.get`). Read again every half second
// while a download runs, so its progress moves, until a read fails.
import { queryOptions } from "@tanstack/react-query";
import type { SpeechView } from "../../contract/generated";
import type { EngineClient } from "../../shared/engine-client";

export const SPEECH_KEY = ["speech"] as const;

const downloading = (view: SpeechView | undefined) =>
  (view?.local.some((model) => model.state === "downloading") ?? false) ||
  view?.tts?.local.state === "downloading";

export const speechQuery = (engine: EngineClient) =>
  queryOptions({
    queryKey: SPEECH_KEY,
    queryFn: () => engine.request("speech.get", {}),
    refetchInterval: ({ state }) =>
      state.status !== "error" && downloading(state.data) ? 500 : false,
  });
