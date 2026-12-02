// A file Atlas made, open beside the Trail's list (old Atlas apps/desktop/src/renderer/views/atlas/
// TrailPaper.tsx `FileView`): what it is and who it was for, when it was made and its size, its
// preview, and its keys (FileKeys.tsx). A PDF shows its pages; a workbook its sheet grid; another
// Office file, or a workbook the engine can't read, the view-only PDF Atlas makes of it (with no
// PDF copy, a sent workbook's words); a web page runs sealed; a text file its words; a recording
// plays. A Drive file's grid or pages are the file as it is now in the rep's Drive, and say in one
// line when they are the version Atlas made instead. A preview that can't be drawn says so, with
// Retry.
import { useQueryClient } from "@tanstack/react-query";
import { lazy, type ReactNode, Suspense, useEffect, useId, useState } from "react";
import type { DriveState } from "../../../contract/generated";
import { type OpenFile, useFile, useFilePdf, useFileSheets, useFileText } from "../../api/files";
import { Icon } from "../../components/icon";
import { Skeleton } from "../../components/page";
import { Button } from "../../components/ui/button";
import { whenOf } from "../../lib/time";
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
        title="This file isn't in What Atlas did any more"
        onClose={onClose}
      >
        <Note>It was removed, or it was stopped before Atlas wrote it.</Note>
      </Card>
    );
  }
  const made = whenOf(new Date(open.at));
  const when = [made.charAt(0).toUpperCase() + made.slice(1), open.bytes && sizeOf(open.bytes)]
    .filter(Boolean)
    .join(" · ");
  return (
    <Card titleId={titleId} label={fileHead(open)} title={open.name} when={when} onClose={onClose}>
      {/* Its keys under its name, in view before the preview (round 8 sweep: they sat below the
          fold under a long PDF). */}
      <FileKeys file={open} />
      <FileBody file={open} />
      {open.verification && (
        <p role="status">
          Checks: content {open.verification.content}, layout {open.verification.layout},
          calculation {open.verification.calculation}. {open.verification.warnings.join(" ")}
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

/** A file's preview by its kind, as the Trail and the side pane draw it. */
/** `zoom`: a PDF's or Office file's pages offer zoom keys (the chat's preview pane leaves them out). */
export function FileBody({ file, zoom = true }: { file: OpenFile; zoom?: boolean }) {
  if (file.kind === "image" || file.kind === "video" || file.kind === "audio")
    return <MediaPreview file={file} />;
  if (isCanvas(file)) return <CanvasFrame file={file} />;
  if (file.kind === "doc") return <DocPane file={file} />;
  if (file.retained && isWebPage(file)) return <SealedPage file={file} />;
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

/** A workbook's sheet grid; if the engine can't read its sheets, its PDF pages instead, or its
 * words when Atlas has no PDF copy of it (`noPdfCopy`). */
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
    if (file.noPdfCopy) return <TextPreview file={file} />;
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

/** The one line a Drive file's preview shows when it is the version Atlas made, not the file as
 * it is now: the Drive couldn't be read, or the rep removed the file from it, which the file's
 * card learns by reading its files again. */
function DriveLine({ file, state }: { file: OpenFile; state?: DriveState | null }) {
  const client = useQueryClient();
  useEffect(() => {
    if (state !== "removed") return;
    void client.invalidateQueries({ queryKey: ["session-files"] });
    void client.invalidateQueries({ queryKey: ["file", file.id] });
  }, [state, client, file.id]);
  if (state !== "stale" && state !== "removed") return null;
  const drive = file.driveFile?.provider === "microsoft" ? "OneDrive" : "Drive";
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
  // pdf.js refusing the bytes is a failure to show, as much as a read that failed.
  const [refused, setRefused] = useState(false);
  const onFailed = () => setRefused(true);
  const retry = () => {
    setRefused(false);
    void pdf.refetch();
  };

  // A read again of pages already drawn (a Drive file's removal noticed) keeps them in view.
  if (pdf.isFetching && !(pdf.data && !refused))
    return <PreviewWaiting office={file.kind === "office"} />;
  if (pdf.isError || refused || !pdf.data) {
    // An Office file Atlas kept shows its words instead, with one calm line saying why.
    const words = file.kind === "office" && file.retained;
    const drawn = isDeck(file.name) ? "these slides" : "these pages";
    return (
      <div className="flex flex-col items-start gap-3">
        <div className="flex flex-wrap items-center gap-3">
          {words ? (
            <p role="status" className="m-0 text-meta text-ink-2">
              Atlas couldn&apos;t draw {drawn} here, so these are their words.
            </p>
          ) : (
            <p role="alert" className="m-0 text-meta text-ink-2">
              {file.kind === "office"
                ? "Could not render this preview. You can retry or export the original file."
                : "Could not render this PDF. It may be damaged, protected or too large. You can retry or export the original."}
            </p>
          )}
          <Button variant="quiet" size="sm" onClick={retry}>
            Retry preview
          </Button>
        </div>
        {words && <TextPreview file={file} />}
      </div>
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
