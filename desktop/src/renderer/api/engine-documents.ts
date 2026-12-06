// What the engine lists Atlas wrote (briefs, the documents Atlas made in the user's chats, their
// routines' reports and its own work's) presented on Home, Documents and the document reader.
import { answerOf } from "../../shared/engine-client";
import type { DocumentSummary as WireDocument } from "../../contract/generated";
import type { EngineClient } from "../../shared/engine-client";
import type { DocSummary } from "./documents";
import type { Reads } from "./source-map";

const iso = (at: number) => new Date(at * 1000).toISOString();
const summary = (d: WireDocument): DocSummary => ({
  id: d.id,
  kind: d.kind,
  title: d.title,
  // A brief's first words; a file's line Atlas wrote when it saved it, else its first sentence.
  line: d.preview ?? "",
  ...(d.made_in ? { from: d.made_in } : {}),
  // A web page or a Canvas is a dashboard, with its own icon.
  ...(d.page ? { page: true } : {}),
  at: iso(d.created_at),
  forDate: d.for_date,
  readAt: d.read_at == null ? null : iso(d.read_at),
  meetingId: d.meeting_id,
  taskId: d.task_id,
  startsAt: d.starts_at ?? undefined,
  ...(d.file_id ? { file: d.file_id } : {}),
  ...(d.session_id ? { session: d.session_id } : {}),
  ...(d.area ? { area: d.area } : {}),
  ...(d.skill_id ? { skillId: d.skill_id } : {}),
  ...(d.routine_id ? { routine: { id: d.routine_id, name: d.made_in ?? "" } } : {}),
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
});

export function engineDocuments(engine: EngineClient): Reads<"documents"> {
  return {
    documents: async () => {
      const read = await engine.request("document.list", {});
      const documents = read.documents.map(summary);
      // The day line counts this week's unread.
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
