// Settings › Models › Audio (Audio understanding) read: cloud and local native audio models (`audio.get`).
import { queryOptions } from "@tanstack/react-query";
import type { EngineClient } from "../../shared/engine-client";

export const AUDIO_KEY = ["audio"] as const;

export const audioQuery = (engine: EngineClient) =>
  queryOptions({ queryKey: AUDIO_KEY, queryFn: () => engine.request("audio.get", {}) });
