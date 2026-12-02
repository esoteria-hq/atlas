// The Documents page (old Atlas apps/desktop/src/renderer/views/atlas/DocumentsScreen.tsx; old
// Atlas ADR-1858): every document Atlas writes for the rep, and one open in the reader when the
// page is on a document. Not in the rail: Home stays lit while the rep is here. Opening a
// document stamps it read, so every list says so at once.
import { useStore } from "@nanostores/react";
import { useEffect, useState } from "react";
import { useDocument, useDocuments, useMarkRead } from "../../api/documents";
import { useFileText } from "../../api/files";
import { Empty, Page, ReadFailed, Skeleton } from "../../components/page";
import { Button } from "../../components/ui/button";
import { useNavigator } from "../../store/nav";
import { documentAsk, documentsListAsk } from "../page-ask/page-asks";
import { LineAsk } from "../page-ask/LineAsk";
import { PageAsk } from "../page-ask/PageAsk";
import { trailIdOfFile } from "../shell/links";
import { useScreenMeta } from "../shell/screen-meta";
import { DocumentList } from "./DocumentList";
import { DocumentReader } from "./DocumentReader";
import { type DocTab, isDocTab, NONE_YET, SOME_UNREAD, todayLine } from "./documents-words";

export function DocumentsPage() {
  const id = useStore(useNavigator().$nav).id;
  return id ? <OneDocument id={id} /> : <AllDocuments />;
}

function AllDocuments() {
  useScreenMeta({ crumbs: [["Home", ["home"]], ["Documents"]] });
  const navigator = useNavigator();
  const view = useStore(navigator.$nav).view;
  const tab: DocTab = isDocTab(view?.kind) ? view.kind : "all";
  const documents = useDocuments();
  const retry = () => void documents.refetch();
  const list = documents.data;
  // R110: a read that failed says so only when there is nothing to show: a list it had stays, and
  // a read that failed earlier (Home's, behind a busy engine) shows the skeleton while it is read
  // again on arrival, never a bare error over a read still under way.
  const [opened] = useState(() => Date.now());
  const stale = documents.isFetching && documents.errorUpdatedAt < opened;
  const failedRead = documents.isError && !list && !stale;

  const tryAgain = [{ label: "Try again", run: retry }];
  // A line that says Atlas couldn't read offers Try again alone, not the example (N1).
  const failed = { ...documentsListAsk(list), example: undefined };
  // A failed read and an empty list each say so once, in the body (R29): no line above them.
  const empty = !!list && list.documents.length === 0 && !list.unreadable;
  const line =
    failedRead || empty ? undefined : list?.unreadable ? (
      <LineAsk text={SOME_UNREAD} acts={tryAgain} spec={failed} />
    ) : (
      <LineAsk
        text={
          !list
            ? "Reading your documents."
            : list.documents.length === 0
              ? NONE_YET
              : todayLine(list.counts)
        }
        spec={documentsListAsk(list)}
      />
    );

  return (
    // The line says what today held and what's unread; counts above it said it twice (round 8).
    <Page title="Documents" icon="doc" measure="read" line={line}>
      {failedRead ? (
        <ReadFailed what="your documents" busy={documents.isFetching} onRetry={retry} />
      ) : empty ? (
        <Empty title="Atlas hasn't written anything for you yet." />
      ) : list ? (
        <DocumentList
          list={list}
          tab={tab}
          onTab={(kind) => navigator.remember({ kind })}
          onOpen={(open) => navigator.go("documents", { id: open })}
        />
      ) : (
        <Skeleton rows={3} height={54} />
      )}
    </Page>
  );
}

function OneDocument({ id }: { id: string }) {
  const navigator = useNavigator();
  const document = useDocument(id);
  const open = document.data;
  // A document goes back to where it was opened from (Rule B.4): opened from Home, its crumb is
  // Home, so Escape and the crumb land on the Home row that opened it (Rule C.6); from anywhere
  // else, Documents. Earlier and Later replace the step, so they keep where it was opened from.
  const fromHome = useStore(navigator.$nav).history.at(-1)?.section === "home";
  const title = open ? open.document.title : "Document";
  useScreenMeta({
    crumbs: fromHome ? [["Home", ["home"]], [title]] : [["Documents", ["documents"]], [title]],
  });
  // A file document's words are its preview's, not its sections': the page's ask reads them too.
  const fileWords = useFileText(open?.document.file ?? null);
  const markRead = useMarkRead().mutate;
  const unread = open ? open.document.readAt === null : false;
  useEffect(() => {
    if (unread) markRead(id);
  }, [unread, id, markRead]);

  return (
    // Brand v5: an open document's own title is the page's heading; the collection's name is in
    // the breadcrumb, never larger than the document.
    <Page title="Documents" measure="read" ownTitle={!!open} docked={!!open}>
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
          // The box keeps to the page's 760 px reading column, as a person's does (R23).
          kept={`document-page:${open.document.id}`}
          keep={`document:${open.document.id}`}
        />
      )}
    </Page>
  );
}
