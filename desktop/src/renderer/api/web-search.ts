// Settings › Search's read: every web search provider, what each does, where its key is read from,
// the user's pick and the one searches go to now (`web_search.get`). No answer holds a key.
import { queryOptions } from "@tanstack/react-query";
import type { EngineClient } from "../../shared/engine-client";

export const WEB_SEARCH = ["web_search"] as const;

export const webSearchQuery = (engine: EngineClient) =>
  queryOptions({ queryKey: WEB_SEARCH, queryFn: () => engine.request("web_search.get", {}) });
