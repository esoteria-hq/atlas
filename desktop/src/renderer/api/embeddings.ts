// Settings › Models › Embeddings read: local ONNX models with download progress, cloud providers
// with key status, and the active mode (`local`, `cloud`, or `static`). Polls every 500ms while a
// local model download is running.
import { queryOptions } from "@tanstack/react-query";
import type { EmbeddingsView } from "../../contract/generated";
import type { EngineClient } from "../../shared/engine-client";

export const EMBEDDINGS_KEY = ["embeddings"] as const;

const downloading = (view: EmbeddingsView | undefined) =>
  view?.local.some((model) => model.state === "downloading") ?? false;

export const embeddingsQuery = (engine: EngineClient) =>
  queryOptions({
    queryKey: EMBEDDINGS_KEY,
    queryFn: () => engine.request("embeddings.get", {}),
    refetchInterval: ({ state }) =>
      state.status !== "error" && downloading(state.data) ? 500 : false,
  });
