// Opens a document from Home: the message it was sent in, where Atlas sent it in a chat, else its
// own page.
import type { DocSummary } from "../../api/documents";
import { useDocumentsApi } from "../../api/engine-documents";
import { useNavigator } from "../../store/nav";

export function useOpenDoc(): (doc: DocSummary) => void {
  const navigator = useNavigator();
  const documentsApi = useDocumentsApi();
  return (doc) => {
    const delivery = doc.attachment?.primaryDelivery;
    if (!delivery) return navigator.go("documents", { id: doc.id });
    if (doc.readAt === null) void documentsApi.markDocumentRead(doc.id).catch(() => undefined);
    navigator.go("session", { id: delivery.session_id, message: `s${delivery.message_id}` });
  };
}
