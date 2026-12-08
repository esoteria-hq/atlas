// Settings › Image's read: every model Atlas can make pictures with, each provider's key (never the
// key itself), and the one in use (`image.get`).
import { queryOptions } from "@tanstack/react-query";
import type { EngineClient } from "../../shared/engine-client";

export const IMAGE_KEY = ["image"] as const;

export const imageQuery = (engine: EngineClient) =>
  queryOptions({ queryKey: IMAGE_KEY, queryFn: () => engine.request("image.get", {}) });
