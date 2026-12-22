// A file Atlas made, open beside the Trail's list: what it is, its preview and its keys.
import "./pdf-preview.css";
import { useQueryClient } from "@tanstack/react-query";
import { lazy, type ReactNode, Suspense, useEffect, useId, useState } from "react";
import type { DriveState } from "../../../contract/generated";
import { type OpenFile, useFile, useFilePdf, useFileSheets, useFileText } from "../../api/files";
import { Icon } from "../../components/icon";
import { Skeleton } from "../../components/page";
import { Button } from "../../components/ui/button";
import { whenOf } from "../../lib/time";
import { useMinute } from "../../lib/use-now";
import { CanvasFrame } from "./CanvasFrame";
import { DocPane } from "./DocPane";
import { FileKeys } from "./FileKeys";
import { fileHead, sizeOf } from "./file-words";
import { MediaPreview } from "./MediaPreview";
import { PreviewWaiting } from "./PreviewWaiting";
import { isCanvas } from "./download";
import { isWebPage, SealedPage } from "./SealedPage";
import { SheetGrid } from "./SheetGrid";
import { FileWordsView, isDeck } from "./TextViews";

const PdfPages = lazy(() => import("./PdfPages"));

export function FileView({ id, onClose }: { id: string; onClose: () => void }) {
  const titleId = useId();
  const file = useFile(id);
  const now = useMinute();
  const open = file.data;
  if (file.isError) {
    return (
      <Card
        titleId={titleId}
        label="File"
        title="Atlas can't open this file right now."
        onClose={onClose}
      >
        <Note>
          It tries again when it&apos;s back.{" "}
          <Button variant="quiet" size="sm" onClick={() => void file.refetch()}>
            Try again
          </Button>
        </Note>
      </Card>
    );
  }
  if (open === undefined) return <Skeleton />;
  if (open === null) {
    return (
      <Card
        titleId={titleId}
        label="File"
        title="This file isn't in Activity any more"
        onClose={onClose}
      >
        <Note>It was removed, or it was stopped before Atlas wrote it.</Note>
      </Card>
    );
  }
  const made = whenOf(new Date(open.at), now);
  const when = [
    made.charAt(0).toUpperCase() + made.slice(1),
    open.meta.bytes && sizeOf(open.meta.bytes),
  ]
    .filter(Boolean)
    .join(" · ");
  return (
    <Card titleId={titleId} label={fileHead(open)} title={open.name} when={when} onClose={onClose}>
      <FileKeys file={open} />
      <FileBody file={open} />
      {open.meta.verification && (
        <p role="status">
          Checks: content {open.meta.verification.content}, layout {open.meta.verification.layout},
          calculation {open.meta.verification.calculation}.{" "}
          {open.meta.verification.warnings.join(" ")}
        </p>
      )}
    </Card>
  );
}

function Note({ children }: { children: ReactNode }) {
  return (
    <p className="m-0 flex flex-wrap items-center gap-3 rounded-paper px-4 py-3.5 text-body shadow-[inset_0_0_0_1px_var(--color-hair-2)]">
      {children}
    </p>
  );
}

function Card({
  titleId,
  label,
  title,
  when,
  onClose,
  children,
}: {
  titleId: string;
  label: string;
  title: string;
  when?: string;
  onClose: () => void;
  children: ReactNode;
}) {
  return (
    <article
      aria-labelledby={titleId}
      className="flex min-w-0 flex-col gap-4 rounded-paper-2 bg-paper-2 px-6 py-[22px] shadow-[inset_0_0_0_1px_var(--color-hair-2)]"
    >
      <div className="flex flex-col gap-1">
        <div className="flex items-center gap-2">
          <span className="label flex-1">{label}</span>
          <Button variant="plain" size="icon-sm" aria-label="Close" title="Close" onClick={onClose}>
            <Icon name="x" size="s" />
          </Button>
        </div>
        <h2 id={titleId} className="m-0 text-title font-medium [overflow-wrap:anywhere]">
          {title}
        </h2>
        {when && <span className="text-faint text-ink-3">{when}</span>}
      </div>
      {children}
    </article>
  );
}

export function FileBody({ file, zoom = true }: { file: OpenFile; zoom?: boolean }) {
  if (file.kind === "image" || file.kind === "video" || file.kind === "audio")
    return <MediaPreview file={file} />;
  if (isCanvas(file)) return <CanvasFrame file={file} />;
  if (file.kind === "doc") return <DocPane file={file} />;
  if (file.meta.retained && isWebPage(file)) return <SealedPage file={file} />;
  if (file.kind === "office" && isWorkbook(file.name)) return <WorkbookPreview file={file} />;
  if (file.kind === "pdf" || file.kind === "office") {
    return (
      <div className="file-preview-stage">
        <PdfPreview file={file} zoom={zoom} />
      </div>
    );
  }
  if (file.kind === "text" || file.kind === "markdown") return <TextPreview file={file} />;
  return (
    <Note>
      <Icon name="file" size="s" />
      Atlas can&apos;t show this kind of file here. Download it, or save it to your Drive to read it
      in the app.
    </Note>
  );
}

const isWorkbook = (name: string) => /\.xlsx?$/i.test(name);

function WorkbookPreview({ file }: { file: OpenFile }) {
  const sheets = useFileSheets(file.id);
  if (sheets.isPending) {
    return (
      <p role="status" className="m-0 text-meta text-ink-3">
        Opening the file
      </p>
    );
  }
  if (sheets.isError) {
    if (file.meta.preview?.noPdfCopy) return <TextPreview file={file} />;
    return (
      <div className="file-preview-stage">
        <PdfPreview file={file} />
      </div>
    );
  }
  return (
    <>
      <DriveLine file={file} state={sheets.data.drive} />
      <SheetGrid sheets={sheets.data.sheets} />
    </>
  );
}

function DriveLine({ file, state }: { file: OpenFile; state?: DriveState | null | undefined }) {
  const client = useQueryClient();
  useEffect(() => {
    if (state !== "removed") return;
    void client.invalidateQueries({ queryKey: ["session-files"] });
    void client.invalidateQueries({ queryKey: ["file", file.id] });
  }, [state, client, file.id]);
  if (state !== "stale" && state !== "removed") return null;
  const drive = file.drive?.file.provider === "microsoft" ? "OneDrive" : "Drive";
  return (
    <p role="status" className="m-0 text-meta text-ink-2">
      {state === "stale"
        ? "This is the version Atlas made. It may be out of date."
        : `This is the version Atlas made. The file was removed from your ${drive}.`}
    </p>
  );
}

function PdfPreview({ file, zoom = true }: { file: OpenFile; zoom?: boolean }) {
  const pdf = useFilePdf(file.id);
  const [refused, setRefused] = useState(false);
  const onFailed = () => setRefused(true);
  const retry = () => {
    setRefused(false);
    void pdf.refetch();
  };

  if (pdf.isFetching && !(pdf.data && !refused))
    return <PreviewWaiting office={file.kind === "office"} />;
  if (pdf.isError || refused || !pdf.data) {
    return file.kind === "office" && file.meta.retained ? (
      <WordsInstead file={file} onRetry={retry} />
    ) : (
      <NoPreview onRetry={retry}>
        {file.kind === "office"
          ? "Could not render this preview. You can retry or export the original file."
          : "Could not render this PDF. It may be damaged, protected or too large. You can retry or export the original."}
      </NoPreview>
    );
  }
  return (
    <>
      <DriveLine file={file} state={pdf.data.drive} />
      <Suspense fallback={<PreviewWaiting />}>
        <PdfPages pdf={pdf.data.pdf} onFailed={onFailed} zoom={zoom} />
      </Suspense>
    </>
  );
}

/** A preview that couldn't be drawn, in the middle of its room, with what to do about it. */
function NoPreview({ onRetry, children }: { onRetry: () => void; children: ReactNode }) {
  return (
    <div className="m-auto flex max-w-[400px] flex-col items-center gap-3 p-6 text-center">
      <Icon name="file" size="l" className="text-ink-4" />
      <p role="alert" className="m-0 text-body text-ink-2">
        {children}
      </p>
      <Button variant="quiet" size="sm" onClick={onRetry}>
        Retry preview
      </Button>
    </div>
  );
}

/** An office file's words where its pages couldn't be drawn; with no words either, it says only
 * that. */
function WordsInstead({ file, onRetry }: { file: OpenFile; onRetry: () => void }) {
  const text = useFileText(file.id);
  if (text.isError)
    return (
      <NoPreview onRetry={onRetry}>
        Atlas couldn&apos;t show this file here. Download it to open it in its own app.
      </NoPreview>
    );
  return (
    <div className="flex min-w-0 flex-1 flex-col items-start gap-3 overflow-auto p-6">
      <div className="flex flex-wrap items-center gap-3">
        <p role="status" className="m-0 text-meta text-ink-2">
          Atlas couldn&apos;t draw {isDeck(file.name) ? "these slides" : "these pages"} here, so
          these are their words.
        </p>
        <Button variant="quiet" size="sm" onClick={onRetry}>
          Retry preview
        </Button>
      </div>
      <TextPreview file={file} />
    </div>
  );
}

function TextPreview({ file }: { file: OpenFile }) {
  const text = useFileText(file.id);
  if (text.isPending) {
    return (
      <p role="status" className="m-0 text-meta text-ink-3">
        Opening the file
      </p>
    );
  }
  if (text.isError) {
    return (
      <p role="alert" className="m-0 text-meta text-ink-2">
        Text preview is unavailable. Download this file to read it in your app.
      </p>
    );
  }
  return (
    <FileWordsView
      name={file.name}
      document={file.kind === "markdown" || (file.kind === "office" && !isWorkbook(file.name))}
      text={text.data.text}
      truncated={text.data.truncated}
    />
  );
}
