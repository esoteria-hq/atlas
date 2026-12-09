// The Documents page: every document Atlas writes for the user, and one open in the reader.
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
  const [opened] = useState(() => Date.now());
  const stale = documents.isFetching && documents.errorUpdatedAt < opened;
  const failedRead = documents.isError && !list && !stale;

  const tryAgain = [{ label: "Try again", run: retry }];
  const failed = { ...documentsListAsk(list), example: undefined };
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
    <Page title="Documents" measure="read" line={line}>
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
  const fromHome = useStore(navigator.$nav).history.at(-1)?.section === "home";
  const title = open ? open.document.title : "Document";
  useScreenMeta({
    crumbs: fromHome ? [["Home", ["home"]], [title]] : [["Documents", ["documents"]], [title]],
  });
  const fileWords = useFileText(open?.document.file ?? null);
  const markRead = useMarkRead().mutate;
  const unread = open ? open.document.readAt === null : false;
  useEffect(() => {
    if (unread) markRead(id);
  }, [unread, id, markRead]);

  return (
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
