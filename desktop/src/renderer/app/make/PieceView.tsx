// An opened piece as a full-width focus reader: a slim top studio bar holding the title, inline
// versions, Details popover, Say what to change drawer toggle, Download (⌘Return) and Close;
// beneath it a 100%-width preview stage, with an on-demand slide-over revise drawer when opened.
import { DismissableLayer } from "@radix-ui/react-dismissable-layer";
import { useQueryClient } from "@tanstack/react-query";
import { useStore } from "@nanostores/react";
import { type ReactNode, useEffect, useId, useRef, useState } from "react";
import type { ArtifactView } from "../../../contract/generated";
import { chatOf, openFile, useFilesApi } from "../../api/published-files";
import { CardMainKey, pressMainKey } from "../../components/card-frame";
import { Icon } from "../../components/icon";
import { OpenLayer } from "../../components/open-layer";
import { ComposeKeycaps } from "../../components/say";
import { toast } from "../../components/toast";
import { Button } from "../../components/ui/button";
import { attempt } from "../../lib/attempt";
import { useComposeKey } from "../../lib/compose-key";
import { showInFolderWord } from "../../lib/platform";
import { pastWhenOf } from "../../lib/time";
import { after } from "../../lib/timers";
import { useMinute } from "../../lib/use-now";
import { cn } from "../../lib/utils";
import { useNavigator } from "../../store/nav";
import { useReach } from "../../store/reach";
import { downloadFile, isCanvas } from "../files/download";
import { DRIVE } from "../files/DriveFileKey";
import { refusedWords } from "../files/FileKeys";
import { FileBody } from "../files/FileView";
import { SharePanel } from "../files/SharePanel";
import { fileWord, sizeOf } from "../files/file-words";
import { useChatStores } from "../session";
import { CloseKey } from "./CloseKey";
import { KIND_MARK } from "./kinds";
import { changeVersionHeading, MAKE_WORDS } from "./make-words";
import { type Piece, titleOf } from "./pieces";
import { Versions } from "./Versions";

export const DELETE_AGAIN_MS = 4_000;

const isWorkbook = (name: string) => /\.xlsx?$/i.test(name);
const isPdfOrPagedOffice = (file: ArtifactView) =>
  file.kind === "pdf" || (file.kind === "office" && !isWorkbook(file.name));

export function PieceView({
  piece,
  selected,
  onSelect,
  changing,
  revising,
  onToggleRevise,
  onClose,
  onDeleted,
  pending = false,
  reviseBox,
  canvas,
  picture,
}: {
  piece: Piece;
  selected: string;
  onSelect: (id: string) => void;
  changing: boolean;
  revising: boolean;
  onToggleRevise: (open?: boolean) => void;
  onClose: () => void;
  onDeleted: () => void;
  /** Something said of it waits to be sent: that is the thing to do next, and Download steps
   * back. */
  pending?: boolean;
  reviseBox: ReactNode;
  canvas?: ReactNode;
  /** A picture to point at, with the box that changes it below: it opens no panel. */
  picture?: ReactNode;
}) {
  const [sharingFor, setSharingFor] = useState<string | null>(null);
  const shown = piece.versions.find((one) => one.id === selected) ?? piece.versions[0];
  const titleId = useId();
  if (!shown) return null;
  const sharing = sharingFor === shown.id;
  const shownIndex = piece.versions.findIndex((one) => one.id === shown.id);
  const versionNumber = piece.versions.length - Math.max(shownIndex, 0);
  const paged = piece.kind !== "canvas" && isPdfOrPagedOffice(shown);

  return (
    <OpenLayer onClose={onClose}>
      <section
        aria-labelledby={titleId}
        data-piece-open={piece.id}
        onKeyDown={(event) => pressMainKey(event, true)}
        className="flex min-h-0 flex-1 flex-col gap-3"
      >
        <header
          data-piece-bar=""
          className="flex flex-wrap items-center justify-between gap-3 rounded-paper-2 bg-paper-2 px-4 py-2.5 shadow-(--shadow-sheet)"
        >
          <div className="flex min-w-0 flex-1 items-center gap-2.5">
            <Icon name={KIND_MARK[piece.kind]} size="s" className="flex-none text-ink-3" />
            <h1
              id={titleId}
              title={shown.name}
              className="m-0 min-w-0 truncate text-title font-medium text-ink"
            >
              {titleOf(shown.name)}
            </h1>
            {(piece.versions.length > 1 || changing) && (
              <Versions
                versions={piece.versions}
                selected={shown.id}
                onSelect={onSelect}
                changing={changing}
              />
            )}
          </div>

          <BarActions
            key={shown.id}
            piece={piece}
            file={shown}
            revising={revising}
            onToggleRevise={() => onToggleRevise()}
            panel={!picture}
            pending={pending}
            sharing={sharing}
            onToggleShare={() => setSharingFor((was) => (was === shown.id ? null : shown.id))}
            onClose={onClose}
            onDeleted={onDeleted}
          />
        </header>

        {sharing && <SharePanel file={openFile(shown)} />}

        <div className="flex min-h-0 flex-1 gap-4 max-[860px]:flex-col">
          <div
            aria-current="true"
            tabIndex={-1}
            data-piece-frame=""
            className={cn(
              "relative flex min-h-[calc(100dvh-165px)] min-w-0 flex-1 flex-col rounded-sheet shadow-(--shadow-line) outline-none",
              // A comment box reaches past the picture it sits on, and must not be cut.
              !picture && "overflow-hidden",
              paged
                ? "bg-paper"
                : shown.kind === "image" || piece.kind === "video" || piece.kind === "audio"
                  ? "items-center justify-center bg-paper p-6 max-[760px]:p-3"
                  : "bg-paper-2 p-6",
            )}
          >
            {picture ?? canvas ?? <Shown file={shown} kind={piece.kind} />}
          </div>

          {revising && !picture && (
            <aside
              aria-label={MAKE_WORDS.placeholderChange}
              data-revise-drawer=""
              className="flex w-[320px] flex-none flex-col justify-between gap-4 rounded-sheet bg-paper-2 p-4 shadow-(--shadow-sheet) max-[860px]:w-full"
            >
              <div className="flex flex-col gap-3">
                <div className="flex items-center justify-between gap-2">
                  <h2 className="m-0 text-body font-medium text-ink">
                    {piece.versions.length > 1
                      ? changeVersionHeading(versionNumber)
                      : MAKE_WORDS.placeholderChange}
                  </h2>
                  <Button
                    type="button"
                    variant="plain"
                    size="icon-sm"
                    aria-label="Close revise panel"
                    onClick={() => onToggleRevise(false)}
                  >
                    <Icon name="x" size="s" />
                  </Button>
                </div>
                <p className="m-0 rounded-[10px] bg-paper px-3 py-2.5 text-meta text-ink-2">
                  {MAKE_WORDS.reviseHint}
                </p>
              </div>
              <div className="flex flex-col gap-2">
                {reviseBox}
                <SayIt />
              </div>
            </aside>
          )}
        </div>
      </section>
    </OpenLayer>
  );
}

function BarActions({
  piece,
  file,
  revising,
  onToggleRevise,
  panel,
  pending,
  sharing,
  onToggleShare,
  onClose,
  onDeleted,
}: {
  piece: Piece;
  file: ArtifactView;
  revising: boolean;
  onToggleRevise: () => void;
  /** Whether changing it takes a panel of its own. */
  panel: boolean;
  pending: boolean;
  sharing: boolean;
  onToggleShare: () => void;
  onClose: () => void;
  onDeleted: () => void;
}) {
  const filesApi = useFilesApi();
  const queries = useQueryClient();
  const navigator = useNavigator();
  const offline = useStore(useReach().$reach) === "offline";
  const [saving, setSaving] = useState(false);
  const [copy, setCopy] = useState<string | null>(null);
  const [detailsOpen, setDetailsOpen] = useState(false);
  const [confirming, setConfirming] = useState(false);
  const detailsBtnRef = useRef<HTMLButtonElement>(null);

  useEffect(
    () => (confirming ? after(DELETE_AGAIN_MS, () => setConfirming(false)) : undefined),
    [confirming],
  );

  const opened = openFile(file);
  const download = async () => {
    setSaving(true);
    const saved = await downloadFile(filesApi, opened);
    setSaving(false);
    if (saved) setCopy(saved);
  };
  const showDownload = window.atlas.files.showDownload;
  const showCopy = async (path: string) => {
    if (!(await showDownload?.(path).catch(() => false)))
      toast("Atlas couldn't find the copy in your Downloads.");
  };
  const saveToDrive = async () => {
    const placed = await attempt(filesApi.saveFileToDrive(file.id));
    toast(
      placed.ok ? `Saved to your ${DRIVE[placed.value.provider]}.` : refusedWords(placed.error),
    );
    if (placed.ok) void queries.invalidateQueries({ queryKey: ["published-files"] });
  };
  const remove = async () => {
    const gone = await attempt(
      Promise.all(piece.versions.map((version) => filesApi.deleteFile?.(version.id))),
    );
    if (!gone.ok) {
      toast("Atlas could not remove this file.");
      return;
    }
    await queries.invalidateQueries({ queryKey: ["published-files"] });
    onDeleted();
  };
  const drive = !file.drive_file && !isCanvas(file) && !offline;
  const canDelete = !offline && !!filesApi.deleteFile;

  return (
    <div className="flex flex-none flex-wrap items-center gap-1.5" data-piece-foot="">
      <div className="relative">
        <Button
          ref={detailsBtnRef}
          type="button"
          variant="ghost"
          size="sm"
          aria-expanded={detailsOpen}
          aria-haspopup="dialog"
          onClick={() => setDetailsOpen((was) => !was)}
        >
          {MAKE_WORDS.details}
        </Button>
        {detailsOpen && (
          <DismissableLayer
            asChild
            onEscapeKeyDown={(event) => {
              event.preventDefault();
              setDetailsOpen(false);
            }}
            onPointerDownOutside={(event) => {
              const target = event.target;
              if (target instanceof Node && detailsBtnRef.current?.contains(target)) return;
              setDetailsOpen(false);
            }}
          >
            <aside
              aria-label={MAKE_WORDS.details}
              data-details-popover=""
              className="absolute top-[calc(100%+8px)] right-0 z-20 flex w-[280px] flex-col gap-4 rounded-paper bg-paper-2 p-4 shadow-(--shadow-pop)"
            >
              <Details
                piece={piece}
                file={file}
                onOpenChat={() => {
                  setDetailsOpen(false);
                  navigator.go("session", { id: chatOf(file) });
                }}
              />
              <div className="flex flex-wrap items-center gap-1.5 border-t border-hair-2 pt-3">
                {drive && (
                  <Button
                    type="button"
                    variant="quiet"
                    size="sm"
                    onClick={() => {
                      setDetailsOpen(false);
                      void saveToDrive();
                    }}
                  >
                    {MAKE_WORDS.saveToDrive}
                  </Button>
                )}
                <Button
                  type="button"
                  variant="ghost"
                  size="sm"
                  disabled={!canDelete}
                  aria-label={confirming ? MAKE_WORDS.removeForGood : MAKE_WORDS.remove}
                  onClick={() => {
                    if (!confirming) {
                      setConfirming(true);
                      return;
                    }
                    setConfirming(false);
                    setDetailsOpen(false);
                    void remove();
                  }}
                  className="ml-auto"
                >
                  {confirming ? MAKE_WORDS.removeForGood : MAKE_WORDS.remove}
                </Button>
              </div>
            </aside>
          </DismissableLayer>
        )}
      </div>

      {panel && (
        <Button
          type="button"
          variant={revising ? "outline" : "quiet"}
          size="sm"
          aria-pressed={revising}
          onClick={onToggleRevise}
        >
          <Icon name="spark" size="xs" />
          {MAKE_WORDS.placeholderChange}
        </Button>
      )}

      {file.kind === "image" && <CopyPicture file={file} />}

      <Button
        type="button"
        variant={sharing ? "outline" : "quiet"}
        size="sm"
        aria-pressed={sharing}
        disabled={offline}
        onClick={onToggleShare}
      >
        <Icon name="link" size="xs" />
        Share
      </Button>

      {copy && showDownload && (
        <Button size="sm" variant="ghost" onClick={() => void showCopy(copy)}>
          {showInFolderWord()}
        </Button>
      )}

      <CardMainKey
        data-download=""
        quiet={pending}
        disabled={saving || offline}
        onClick={() => void download()}
      >
        <Icon name="download" size="xs" />
        {MAKE_WORDS.download}
      </CardMainKey>

      <CloseKey onClose={onClose} />
    </div>
  );
}

/** The picture on the clipboard, to paste into an email, a message or a document. */
function CopyPicture({ file }: { file: ArtifactView }) {
  const filesApi = useFilesApi();
  const copy = async () => {
    const copied = await attempt(
      filesApi
        .fileBytes(file.id)
        .then((bytes) => asPng(new Blob([new Uint8Array(bytes)], { type: file.media_type })))
        .then((png) => navigator.clipboard.write([new ClipboardItem({ "image/png": png })])),
    );
    toast(copied.ok ? MAKE_WORDS.copiedPicture : MAKE_WORDS.copyFailed);
  };
  return (
    <Button type="button" variant="quiet" size="sm" onClick={() => void copy()}>
      {MAKE_WORDS.copyPicture}
    </Button>
  );
}

/** The clipboard takes no other kind of picture. */
async function asPng(picture: Blob): Promise<Blob> {
  if (picture.type === "image/png") return picture;
  const drawn = await createImageBitmap(picture);
  const canvas = new OffscreenCanvas(drawn.width, drawn.height);
  canvas.getContext("2d")?.drawImage(drawn, 0, 0);
  return canvas.convertToBlob({ type: "image/png" });
}

function Shown({ file, kind }: { file: ArtifactView; kind: Piece["kind"] }) {
  const opened = openFile(file);
  if (kind === "audio" && opened.kind !== "audio")
    return <FileBody file={{ ...opened, kind: "audio" }} />;
  if (kind === "video" && opened.kind !== "video")
    return <FileBody file={{ ...opened, kind: "video" }} />;
  return <FileBody file={opened} />;
}

function Details({
  piece,
  file,
  onOpenChat,
}: {
  piece: Piece;
  file: ArtifactView;
  onOpenChat: () => void;
}) {
  const made = piece.made;
  const now = useMinute();
  const chat = useStore(useChatStores().sessions.$sessions).sessions.find(
    (one) => one.id === chatOf(file),
  );
  const rows: { label: string; value: string; action?: () => void }[] = [
    ...(made
      ? [
          { label: MAKE_WORDS.askedFor, value: made.words },
          ...(made.kind === "picture" && made.ratio !== "auto"
            ? [{ label: MAKE_WORDS.ratio, value: made.ratio }]
            : []),
          ...(made.kind === "picture" && made.files.length
            ? [{ label: MAKE_WORDS.madeFrom, value: made.files.join(", ") }]
            : []),
        ]
      : [
          { label: "Name", value: file.name },
          ...(chat?.title
            ? [{ label: MAKE_WORDS.madeBy, value: chat.title, action: onOpenChat }]
            : []),
        ]),
    { label: MAKE_WORDS.madeAt, value: pastWhenOf(file.created_at * 1000, now) },
    ...(file.drive_file
      ? [{ label: MAKE_WORDS.savedIn, value: DRIVE[file.drive_file.provider] }]
      : []),
  ];
  return (
    <div className="flex flex-col gap-4">
      <div className="flex items-center gap-2.5">
        <span className="flex size-9 flex-none items-center justify-center rounded-paper bg-paper text-ink-2 shadow-(--shadow-line)">
          <Icon name={KIND_MARK[piece.kind]} size="s" />
        </span>
        <span className="flex min-w-0 flex-col">
          <span className="font-medium text-ink">{fileWord(file.name)}</span>
          <span className="text-meta text-ink-3">{sizeOf(file.size)}</span>
        </span>
      </div>
      <dl className="m-0 flex flex-col">
        {rows.map(({ label, value, action }) => (
          <div
            key={label}
            className="flex flex-col gap-0.5 border-t border-hair-2 py-2.5 first:border-t-0 first:pt-0 last:pb-0"
          >
            <dt className="text-faint font-medium text-ink-3">{label}</dt>
            <dd className="m-0 text-meta text-ink [overflow-wrap:anywhere]">
              {action ? (
                <button
                  type="button"
                  onClick={action}
                  className="m-0 cursor-pointer border-0 bg-transparent p-0 text-left text-meta text-ink underline decoration-hair underline-offset-2 hover:decoration-ink"
                >
                  {value}
                </button>
              ) : (
                value
              )}
            </dd>
          </div>
        ))}
      </dl>
      {!chat?.title && (
        <Button type="button" variant="ghost" size="sm" onClick={onOpenChat} className="self-start">
          {MAKE_WORDS.openChat}
        </Button>
      )}
    </div>
  );
}

function SayIt() {
  const key = useComposeKey();
  if (!key) return null;
  return (
    <p
      data-card-say=""
      aria-label={MAKE_WORDS.placeholderChange}
      className="m-0 flex flex-none items-center gap-x-1.5 text-faint whitespace-nowrap text-ink-3"
    >
      <span aria-hidden="true">{key.how}</span>
      <span aria-hidden="true" className="contents">
        <ComposeKeycaps />
      </span>
      <span aria-hidden="true">{MAKE_WORDS.sayIt}</span>
    </p>
  );
}
