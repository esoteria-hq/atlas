// What the engine lists Atlas wrote, presented on Home, Documents and the document reader.
import { answerOf } from "../../shared/engine-client";
import type { DocumentSummary as WireDocument } from "../../contract/generated";
import type { EngineClient } from "../../shared/engine-client";
import type { DocSummary, DocumentsApi } from "./documents";
import { defineEngineApi, useEngineApi } from "./engine-api";

const iso = (at: number) => new Date(at * 1000).toISOString();
const summary = (d: WireDocument): DocSummary => {
  const meeting = {
    ...(d.meeting_id != null ? { id: d.meeting_id } : {}),
    ...(d.starts_at ? { startsAt: d.starts_at } : {}),
  };
  const origin = {
    ...(d.made_in ? { from: d.made_in } : {}),
    ...(d.task_id ? { taskId: d.task_id } : {}),
    ...(d.area ? { area: d.area } : {}),
    ...(d.skill_id ? { skillId: d.skill_id } : {}),
    ...(d.routine_id ? { routine: { id: d.routine_id, name: d.made_in ?? "" } } : {}),
  };
  const attachment = {
    ...(d.file_id ? { file: d.file_id } : {}),
    ...(d.session_id ? { session: d.session_id } : {}),
    ...(d.page ? { page: true } : {}),
    ...(d.primary_delivery ? { primaryDelivery: d.primary_delivery } : {}),
  };
  return {
    id: d.id,
    kind: d.kind,
    title: d.title,
    line: d.preview ?? "",
    at: iso(d.created_at),
    forDate: d.for_date,
    readAt: d.read_at == null ? null : iso(d.read_at),
    ...(Object.keys(meeting).length ? { meeting } : {}),
    ...(Object.keys(origin).length ? { origin } : {}),
    ...(Object.keys(attachment).length ? { attachment } : {}),
    ...(d.sources?.length
      ? {
          sources: {
            records: d.sources.map((s) => ({
              title: s.title,
              ...(s.detail ? { detail: s.detail } : {}),
            })),
            more: d.more_sources ?? 0,
          },
        }
      : {}),
  };
};

export function engineDocuments(engine: EngineClient): DocumentsApi {
  return {
    documents: async () => {
      const read = await engine.request("document.list", {});
      const documents = read.documents.map(summary);
      const unread = documents.filter(
        (d) => !d.readAt && Date.now() - Date.parse(d.at) <= 7 * 86400000,
      );
      return {
        documents,
        today: read.today,
        counts: {
          today: documents.filter((d) => d.forDate === read.today).length,
          unread: unread.length,
        },
      };
    },
    document: async (id) => {
      const { document } = await engine.request("document.get", { id });
      if (!document) return null;
      return {
        document: summary(document),
        sections: [{ key: "brief", label: "", md: document.body }],
      };
    },
    markDocumentRead: async (id) =>
      iso((await engine.once("document.read", { id }).then(answerOf)).read_at),
  };
}

export const documentsApi = defineEngineApi<DocumentsApi>("documents", engineDocuments);

export function useDocumentsApi(): DocumentsApi {
  return useEngineApi(documentsApi);
}
