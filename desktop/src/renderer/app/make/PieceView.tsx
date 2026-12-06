// An opened piece (FIX-SPEC-R6 S13; REDESIGN-R6 5.4), in place of the gallery with the box above:
// over it `Ask about this`, which puts focus in that box, whose words go to the piece's chat; the
// piece as a plain sheet on the paper ground at the left, as large as fits; at the right its
// details (what was asked, the chat that made it, when, the drive it is saved in), under its
// versions when it has two or more; under them R5's three-key foot, More at the left (Open the
// chat, Save to Drive, Delete) and Download as the one black key, which ⌘Return presses, and beside
// the keys the page's one invitation, to say what to change. Delete takes two presses in place, 4 s
// apart at most; no dialog, and no Undo, since the engine keeps no deleted file. Escape closes it
// (Rule B), and so does the Close key in the ground's corner. A piece is kept by the engine, on no
// folder of this computer, so Show in Finder (Show in folder off a Mac) comes only once Download
// saved a copy, and shows that copy.
import { useQueryClient } from "@tanstack/react-query";
import { useStore } from "@nanostores/react";
import { type ReactNode, useEffect, useId, useState } from "react";
import type { ArtifactView } from "../../../contract/generated";
import { chatOf, openFile } from "../../api/published-files";
import { useSources } from "../../api/sources";
import { CardFoot, CardMainKey, pressMainKey } from "../../components/card-frame";
import { Icon } from "../../components/icon";
import { OpenLayer } from "../../components/open-layer";
import { ComposeKeycaps } from "../../components/say";
import { toast } from "../../components/toast";
import { Button } from "../../components/ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from "../../components/ui/dropdown-menu";
import { useComposeKey } from "../../lib/compose-key";
import { pastWhenOf } from "../../lib/time";
import { after } from "../../lib/timers";
import { attempt } from "../../lib/attempt";
import { showInFolderWord } from "../../lib/platform";
import { useNavigator } from "../../store/nav";
import { bringOpenedIntoView } from "../../lib/scroll-into-view";
import { useReach } from "../../store/reach";
import { cn } from "../../lib/utils";
import { FileBody } from "../files/FileView";
import { downloadFile, isCanvas } from "../files/download";
import { refusedWords } from "../files/FileKeys";
import { DRIVE } from "../files/DriveFileKey";
import { fileWord, sizeOf } from "../files/file-words";
import { usePicture } from "../files/PictureViewer";
import { viewedPicture } from "../files/viewed-pictures";
import { useChatStores } from "../session";
import { CloseKey } from "./CloseKey";
import { KIND_MARK } from "./kinds";
import { MAKE_WORDS } from "./make-words";
import type { Piece } from "./pieces";
import { Versions } from "./Versions";

/** How long Delete for good waits for its second press. */
export const DELETE_AGAIN_MS = 4_000;

export function PieceView({
  piece,
  selected,
  onSelect,
  changing,
  onClose,
  onDeleted,
  onAsk,
  canvas,
}: {
  piece: Piece;
  /** The version shown; the newest on open. */
  selected: string;
  onSelect: (id: string) => void;
  changing: boolean;
  onClose: () => void;
  /** The piece is gone: back to the gallery. */
  onDeleted: () => void;
  /** `Ask about this`: focus to the box, whose words go to the piece's chat. */
  onAsk: () => void;
  /** Atlas's own Canvas worked in place (S34, Builder C's), drawn in place of the plain one. */
  canvas?: ReactNode;
}) {
  const shown = piece.versions.find((one) => one.id === selected) ?? piece.versions[0];
  const titleId = useId();
  // F2: the foot (Download, the one main key, and the printed invitation) is in view as a version
  // shows, once its layout has settled; the picture above is sized to leave it room.
  const shownId = shown?.id;
  useEffect(
    () =>
      shownId === undefined
        ? undefined
        : bringOpenedIntoView(() =>
            document.querySelector<HTMLElement>(
              `[data-piece-open="${CSS.escape(piece.id)}"] [data-piece-foot]`,
            ),
          ),
    [shownId, piece.id],
  );
  if (!shown) return null;
  return (
    <OpenLayer onClose={onClose}>
      <section
        aria-labelledby={titleId}
        data-piece-open={piece.id}
        onKeyDown={(event) => pressMainKey(event, true)}
        className="flex flex-col gap-3"
      >
        <h2 id={titleId} className="sr-only">
          {shown.name}
        </h2>
        <div className="flex justify-end">
          <Button type="button" variant="quiet" size="sm" onClick={onAsk}>
            <Icon name="spark" size="xs" />
            {MAKE_WORDS.askAbout}
          </Button>
        </div>
        <div className="flex gap-6 max-[760px]:flex-col">
          <div
            aria-current="true"
            data-piece-frame=""
            className="relative flex min-w-0 flex-1 justify-center rounded-sheet bg-paper p-8"
          >
            {/* In the ground's corner, inside its 32 px margin, clear of the sheet. */}
            <CloseKey onClose={onClose} className="absolute top-1 right-1 z-10" />
            <div
              className={cn(
                "min-w-0 max-w-full rounded-paper bg-paper-2 p-6 shadow-(--shadow-line)",
                shown.kind !== "image" && "w-full",
              )}
            >
              {piece.kind === "canvas" && canvas ? canvas : <Shown file={shown} />}
            </div>
          </div>
          <aside
            aria-label={MAKE_WORDS.details}
            className="flex w-[240px] flex-none flex-col gap-6 max-[760px]:w-full"
          >
            {piece.versions.length > 1 && (
              <Versions
                versions={piece.versions}
                kind={piece.kind}
                selected={shown.id}
                onSelect={onSelect}
                changing={changing}
              />
            )}
            <Details piece={piece} file={shown} />
          </aside>
        </div>
        <div data-piece-foot="">
          <Foot key={shown.id} file={shown} piece={piece} onDeleted={onDeleted} />
        </div>
      </section>
    </OpenLayer>
  );
}

/** The version in its own viewer: a picture whole, as large as fits; anything else as the file
 * views draw it (a deck's pages, a sheet's grid, a Canvas live, a Doc to edit). */
function Shown({ file }: { file: ArtifactView }) {
  if (file.kind === "image") return <Picture file={file} />;
  return <FileBody file={openFile(file)} />;
}

function Picture({ file }: { file: ArtifactView }) {
  const sources = useSources();
  const { attach, bytes, failed } = usePicture(
    viewedPicture(sources, { id: file.id, name: file.name, mediaType: file.media_type }),
  );
  return (
    <span className="flex min-h-[240px] items-center justify-center">
      {bytes ? (
        <img
          ref={attach}
          alt={file.name}
          data-piece-picture=""
          // F2: as large as fits with room under it for the foot (Download and the printed
          // invitation) at 1280x800 and up; the live session found 320 px too little.
          className="max-h-[calc(100dvh-400px)] max-w-full object-contain"
        />
      ) : failed ? (
        <span role="status" className="text-meta text-ink-3">
          {MAKE_WORDS.pictureFailed}
        </span>
      ) : (
        <span
          role="status"
          aria-label={MAKE_WORDS.openingPicture}
          className="flex w-[360px] max-w-full flex-col gap-3"
        >
          <i className="block h-[200px] animate-skeleton rounded-paper bg-paper-3 motion-reduce:animate-none" />
          <i className="block h-3 w-[58%] animate-skeleton rounded-[6px] bg-paper-3 motion-reduce:animate-none" />
        </span>
      )}
    </span>
  );
}

/** What the shown version is and its size, then what was asked and, for a picture, its ratio and
 * what it was made from; for a piece made elsewhere, the file's name and the chat that made it.
 * Then when it was made, and the drive it is saved in once saved there. */
function Details({ piece, file }: { piece: Piece; file: ArtifactView }) {
  const made = piece.made;
  const chat = useStore(useChatStores().sessions.$sessions).sessions.find(
    (one) => one.id === chatOf(file),
  );
  const rows: [string, string][] = [
    ...(made
      ? [
          [MAKE_WORDS.askedFor, made.words] as [string, string],
          ...(made.kind === "picture" ? [[MAKE_WORDS.ratio, made.ratio] as [string, string]] : []),
          ...(made.kind === "picture" && made.files.length
            ? [[MAKE_WORDS.madeFrom, made.files.join(", ")] as [string, string]]
            : []),
        ]
      : [
          ["Name", file.name] as [string, string],
          ...(chat?.title ? [[MAKE_WORDS.madeBy, chat.title] as [string, string]] : []),
        ]),
    [MAKE_WORDS.madeAt, pastWhenOf(file.created_at * 1000)],
    ...(file.drive_file
      ? [[MAKE_WORDS.savedIn, DRIVE[file.drive_file.provider]] as [string, string]]
      : []),
  ];
  return (
    <div className="flex flex-col gap-5">
      <div className="flex items-center gap-2.5">
        <span className="flex size-9 flex-none items-center justify-center rounded-paper bg-paper-3 text-ink-2">
          <Icon name={KIND_MARK[piece.kind]} size="s" />
        </span>
        <span className="flex min-w-0 flex-col">
          <span className="font-medium text-ink">{fileWord(file.name)}</span>
          <span className="text-meta text-ink-3">{sizeOf(file.size)}</span>
        </span>
      </div>
      <dl className="m-0 flex flex-col">
        {rows.map(([label, value]) => (
          <div
            key={label}
            className="flex flex-col gap-0.5 border-t border-hair-2 py-3 first:border-t-0 first:pt-0"
          >
            <dt className="text-faint font-medium text-ink-3">{label}</dt>
            <dd className="m-0 text-ink [overflow-wrap:anywhere]">{value}</dd>
          </div>
        ))}
      </dl>
    </div>
  );
}

/** More, then Show in Finder once Download saved this version's copy, then Download; and the
 * piece's invitation beside them. */
function Foot({
  file,
  piece,
  onDeleted,
}: {
  file: ArtifactView;
  piece: Piece;
  onDeleted: () => void;
}) {
  const sources = useSources();
  const queries = useQueryClient();
  const navigator = useNavigator();
  const offline = useStore(useReach().$reach) === "offline";
  const [saving, setSaving] = useState(false);
  const [copy, setCopy] = useState<string | null>(null);
  const opened = openFile(file);
  const download = async () => {
    setSaving(true);
    const saved = await downloadFile(sources, opened);
    setSaving(false);
    if (saved) setCopy(saved);
  };
  const showDownload = window.atlas.files.showDownload;
  const showCopy = async (path: string) => {
    if (!(await showDownload?.(path).catch(() => false)))
      toast("Atlas couldn't find the copy in your Downloads.");
  };
  const saveToDrive = async () => {
    const placed = await attempt(sources.saveFileToDrive(file.id));
    toast(
      placed.ok ? `Saved to your ${DRIVE[placed.value.provider]}.` : refusedWords(placed.error),
    );
    if (placed.ok) void queries.invalidateQueries({ queryKey: ["published-files"] });
  };
  const remove = async () => {
    const gone = await attempt(
      Promise.all(piece.versions.map((version) => sources.deleteFile?.(version.id))),
    );
    if (!gone.ok) {
      toast("Atlas could not remove this file.");
      return;
    }
    await queries.invalidateQueries({ queryKey: ["published-files"] });
    onDeleted();
  };
  const drive = !file.drive_file && !isCanvas(file) && !offline;
  return (
    <CardFoot
      menu={
        <>
          <MoreKey
            items={[
              {
                label: MAKE_WORDS.openChat,
                run: () => navigator.go("session", { id: chatOf(file) }),
              },
              ...(drive ? [{ label: MAKE_WORDS.saveToDrive, run: () => void saveToDrive() }] : []),
            ]}
            onDelete={() => void remove()}
            canDelete={!offline && !!sources.deleteFile}
          />
          <SayIt />
        </>
      }
    >
      {copy && showDownload && (
        <Button size="sm" variant="ghost" onClick={() => void showCopy(copy)}>
          {showInFolderWord()}
        </Button>
      )}
      <CardMainKey disabled={saving || offline} onClick={() => void download()}>
        <Icon name="download" size="xs" />
        {MAKE_WORDS.download}
      </CardMainKey>
    </CardFoot>
  );
}

/** The page's one invitation while a piece is open: "Hold ⌥ Space and say it", heard as "Say
 * what to change". */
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

/** The foot's More key. Delete changes the key's own label to Delete for good for 4 s, the menu
 * closed and focus left on the key; a second press within them deletes. */
function MoreKey({
  items,
  onDelete,
  canDelete,
}: {
  items: readonly { label: string; run: () => void }[];
  onDelete: () => void;
  canDelete: boolean;
}) {
  const [open, setOpen] = useState(false);
  const [confirming, setConfirming] = useState(false);
  useEffect(
    () => (confirming ? after(DELETE_AGAIN_MS, () => setConfirming(false)) : undefined),
    [confirming],
  );
  return (
    <DropdownMenu open={open} onOpenChange={(next) => setOpen(confirming ? false : next)}>
      <DropdownMenuTrigger asChild>
        <Button
          size="sm"
          variant="ghost"
          aria-label={confirming ? MAKE_WORDS.removeForGood : "More"}
          data-more-key=""
          onClick={() => {
            if (!confirming) return;
            setConfirming(false);
            onDelete();
          }}
        >
          {confirming ? MAKE_WORDS.removeForGood : <Icon name="more" size="s" />}
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent aria-label="More" align="start">
        {items.map((item) => (
          <DropdownMenuItem key={item.label} onSelect={item.run} className="h-[30px]">
            {item.label}
          </DropdownMenuItem>
        ))}
        <DropdownMenuItem
          disabled={!canDelete}
          onSelect={() => setConfirming(true)}
          className="h-[30px]"
        >
          {MAKE_WORDS.remove}
        </DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}
