// Settings › Models › Video read: cloud and local video understanding models (`video.get`).
import { queryOptions } from "@tanstack/react-query";
import type { EngineClient } from "../../shared/engine-client";

export const VIDEO_KEY = ["video"] as const;

export const videoQuery = (engine: EngineClient) =>
  queryOptions({ queryKey: VIDEO_KEY, queryFn: () => engine.request("video.get", {}) });
