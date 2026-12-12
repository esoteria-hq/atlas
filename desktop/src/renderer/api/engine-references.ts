// Engine-backed RPC client for user-managed references (`references.*`).
import type { ReferenceAddParams, ReferenceView } from "../../contract/generated";
import { answerOf, type EngineClient } from "../../shared/engine-client";
import { defineEngineApi, useEngineApi } from "./engine-api";
import type { AddReferenceInput, ReferenceItem, ReferencesApi } from "./references";

const iso = (seconds: number) => new Date(seconds * 1000).toISOString();

const itemOf = (view: ReferenceView): ReferenceItem => ({
  id: view.id,
  kind: view.kind,
  title: view.title,
  url: view.url,
  note: view.note,
  topics: view.topics,
  fileName: view.file_name,
  bytes: view.bytes,
  createdAt: iso(view.created_at),
  updatedAt: iso(view.updated_at),
  preview: view.preview ?? null,
});

function paramsOf(input: AddReferenceInput): ReferenceAddParams {
  const shared = {
    title: input.title,
    ...(input.note !== undefined ? { note: input.note } : {}),
    ...(input.topics !== undefined ? { topics: input.topics } : {}),
  };
  if (input.kind === "link") return { ...shared, kind: "link", url: input.url };
  if (input.kind === "text") return { ...shared, kind: "text", text: input.text };
  return {
    ...shared,
    kind: "file",
    file_name: input.fileName,
    file_base64: input.fileBase64,
  };
}

function referencesSources(engine: EngineClient): ReferencesApi {
  return {
    referencesList: async () =>
      (await engine.request("references.list", {})).references.map(itemOf),
    addReference: async (input) => {
      const result = await engine.once("references.add", paramsOf(input)).then(answerOf);
      return itemOf(result.reference);
    },
    removeReference: async (id) =>
      (await engine.once("references.remove", { id }).then(answerOf)).removed,
    readReference: async (id) => {
      const result = await engine.request("references.read", { id });
      return {
        reference: itemOf(result.reference),
        content: result.content ?? null,
        isBinary: result.is_binary ?? false,
      };
    },
  };
}

export const referencesApi = defineEngineApi<ReferencesApi>("references", referencesSources);

export function useReferencesApi(): ReferencesApi {
  return useEngineApi(referencesApi);
}
