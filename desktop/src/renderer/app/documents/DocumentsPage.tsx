// The Documents page: every document Atlas writes for the user, and one open in the reader.
import { useStore } from "@nanostores/react";
import { useEffect, useState } from "react";
import { useDocument, useDocuments, useMarkRead } from "../../api/documents";
import { useFileText } from "../../api/files";
import { useRepZone } from "../../api/settings";
import { AtlasLine, Empty, Page, ReadFailed, Skeleton, type Stat } from "../../components/page";
import { Button } from "../../components/ui/button";
import { useNavigator } from "../../store/nav";
import { documentAsk, documentsListAsk } from "../page-ask/page-asks";
import { PageAsk } from "../page-ask/PageAsk";
import { trailIdOfFile } from "../shell/links";
import { useScreenMeta } from "../shell/screen-meta";
import { DocumentList } from "./DocumentList";
import { DocumentReader } from "./DocumentReader";
import { type DocTab, isDocTab, SOME_UNREAD } from "./documents-words";

export function DocumentsPage() {
  const id = useStore(useNavigator().$nav).id;
  return id ? <OneDocument id={id} /> : <AllDocuments />;
}

/** Its kinds and Find stand where the Library's do. */
const LIKE_A_LANE = "gap-6 [&>:first-child]:min-h-[84px]";

function AllDocuments() {
  useScreenMeta({ crumbs: [["Library", ["library"]], ["Documents"]] });
  const navigator = useNavigator();
  const view = useStore(navigator.$nav).view;
  const tab: DocTab = isDocTab(view?.kind) ? view.kind : "all";
  const documents = useDocuments();
  const zone = useRepZone();
  const retry = () => void documents.refetch();
  const list = documents.data;
  const [opened] = useState(() => Date.now());
  const stale = documents.isFetching && documents.errorUpdatedAt < opened;
  const failedRead = documents.isError && !list && !stale;

  const tryAgain = [{ label: "Try again", run: retry }];
  const empty = !!list && list.documents.length === 0 && !list.unreadable;
  const stats: Stat[] =
    list && list.documents.length > 0
      ? [
          ["doc", list.documents.length, list.documents.length === 1 ? "document" : "documents"],
          ...(list.counts.unread > 0 ? [["inbox", list.counts.unread, "unread"] as Stat] : []),
        ]
      : [];
  const line =
    failedRead || empty ? undefined : list?.unreadable ? (
      <AtlasLine text={SOME_UNREAD} acts={tryAgain} />
    ) : !list ? (
      <AtlasLine text="Reading your documents." />
    ) : undefined;
  const canAsk = !failedRead && !empty && !!list;
  const listAsk = (() => {
    if (!canAsk) return null;
    const base = documentsListAsk(list);
    if (!list.unreadable) return base;
    const { example: _example, ...rest } = base;
    return rest;
  })();

  return (
    <Page title="Documents" measure="wide" stats={stats} line={line} className={LIKE_A_LANE}>
      {failedRead ? (
        <ReadFailed what="your documents" busy={documents.isFetching} onRetry={retry} />
      ) : empty ? (
        <Empty icon="doc" title="Atlas hasn't written anything for you yet." />
      ) : list ? (
        <DocumentList
          list={list}
          zone={zone}
          tab={tab}
          onTab={(kind) => navigator.remember({ kind })}
          onGrid={() => navigator.go("library", { tab: "briefs" })}
          onOpen={(open) => navigator.go("documents", { id: open })}
        />
      ) : (
        <Skeleton rows={3} height={54} />
      )}
      {listAsk && <PageAsk spec={listAsk} chatFallback />}
    </Page>
  );
}

function OneDocument({ id }: { id: string }) {
  const navigator = useNavigator();
  const document = useDocument(id);
  const open = document.data;
  const from = useStore(navigator.$nav).history.at(-1)?.section;
  const title = open ? open.document.title : "Document";
  useScreenMeta({
    crumbs: [
      from === "home"
        ? ["Home", ["home"]]
        : from === "documents"
          ? ["Documents", ["documents"]]
          : ["Library", ["library"]],
      [title],
    ],
  });
  const fileWords = useFileText(open?.document.attachment?.file ?? null);
  const markRead = useMarkRead().mutate;
  const unread = open ? open.document.readAt === null : false;
  useEffect(() => {
    if (unread) markRead(id);
  }, [unread, id, markRead]);

  const all = useDocuments().data?.documents ?? [];
  const sameDay = all.filter(
    (one) => one.id !== id && one.forDate === open?.document.forDate && !one.attachment?.file,
  );
  return (
    <Page title="Documents" measure="wide" ownTitle={!!open}>
      {document.isError ? (
        <ReadFailed
          what="this document"
          busy={document.isFetching}
          onRetry={() => void document.refetch()}
        />
      ) : open === undefined ? (
        <Skeleton />
      ) : open === null ? (
        <Empty title="This document isn't here any more.">
          <Button variant="ghost" size="sm" onClick={() => navigator.go("documents")}>
            All documents
          </Button>
        </Empty>
      ) : (
        <DocumentReader
          open={open}
          sameDay={sameDay}
          copyText={fileWords.data?.text}
          onStep={(step) => navigator.replace("documents", { id: step })}
          onOpenDocument={(other) => navigator.go("documents", { id: other })}
          onOpenFile={(file) => navigator.go("trail", { id: trailIdOfFile(file.id) })}
          onOpenMeeting={(meetingId, notAMeeting) =>
            navigator.go(notAMeeting ? "calendar" : "meeting", { id: meetingId })
          }
        />
      )}
      {open && (
        <PageAsk
          key={open.document.id}
          spec={documentAsk(open, fileWords.data?.text)}
          kept={`document-page:${open.document.id}`}
          keep={`document:${open.document.id}`}
        />
      )}
    </Page>
  );
}
