// An opened piece, in place of the gallery with the box above: the piece, its versions, and its
// foot.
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
import { after } from "../../lib/timers";
import { attempt } from "../../lib/attempt";
import { useNavigator } from "../../store/nav";
import { bringOpenedIntoView } from "../../lib/scroll-into-view";
import { useReach } from "../../store/reach";
import { FileBody } from "../files/FileView";
import { downloadFile, isCanvas } from "../files/download";
import { refusedWords } from "../files/FileKeys";
import { DRIVE } from "../files/DriveFileKey";
import { sizeOf } from "../files/file-words";
import { usePicture } from "../files/PictureViewer";
import { viewedPicture } from "../files/viewed-pictures";
import { CloseKey } from "./CloseKey";
import { MAKE_WORDS } from "./make-words";
import type { Piece } from "./pieces";
import { Versions } from "./Versions";

export const DELETE_AGAIN_MS = 4_000;

export function PieceView({
  piece,
  selected,
  onSelect,
  changing,
  onClose,
  onDeleted,
  canvas,
}: {
  piece: Piece;
  selected: string;
  onSelect: (id: string) => void;
  changing: boolean;
  onClose: () => void;
  onDeleted: () => void;
  canvas?: ReactNode;
}) {
  const shown = piece.versions.find((one) => one.id === selected) ?? piece.versions[0];
  const titleId = useId();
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
        <div className="flex gap-6 max-[760px]:flex-col">
          <div className="flex min-w-0 flex-1 flex-col gap-3">
            <div
              aria-current="true"
              data-piece-frame=""
              className="dotlight min-w-0 rounded-[14px] bg-paper-2 p-8 shadow-(--shadow-line)"
            >
              <CloseKey onClose={onClose} className="absolute top-1 right-1 z-10" />
              {piece.kind === "canvas" && canvas ? canvas : <Shown file={shown} />}
            </div>
            {piece.versions.length < 2 && <Details piece={piece} file={shown} />}
          </div>
          {piece.versions.length > 1 && (
            <div className="flex w-[240px] flex-none flex-col gap-6 max-[760px]:w-full">
              <Versions
                versions={piece.versions}
                kind={piece.kind}
                selected={shown.id}
                onSelect={onSelect}
                changing={changing}
              />
              <Details piece={piece} file={shown} />
            </div>
          )}
        </div>
        <div data-piece-foot="">
          <Foot file={shown} piece={piece} onDeleted={onDeleted} />
        </div>
      </section>
    </OpenLayer>
  );
}

function Shown({ file }: { file: ArtifactView }) {
  if (file.kind === "image") return <Picture file={file} />;
  return <FileBody file={openFile(file)} />;
}

function Picture({ file }: { file: ArtifactView }) {
  const sources = useSources();
  const { attach, bytes } = usePicture(
    viewedPicture(sources, { id: file.id, name: file.name, mediaType: file.media_type }),
  );
  return (
    <span className="flex min-h-[240px] items-center justify-center">
      {bytes && (
        <img
          ref={attach}
          alt={file.name}
          data-piece-picture=""
          className="max-h-[calc(100dvh-400px)] max-w-full object-contain"
        />
      )}
    </span>
  );
}

function Details({ piece, file }: { piece: Piece; file: ArtifactView }) {
  const [open, setOpen] = useState(false);
  const id = useId();
  const made = piece.made;
  const rows: [string, string][] = made
    ? [
        [MAKE_WORDS.askedFor, made.words],
        ...(made.kind === "picture" ? [[MAKE_WORDS.ratio, made.ratio] as [string, string]] : []),
        ...(made.kind === "picture" && made.files.length
          ? [[MAKE_WORDS.madeFrom, made.files.join(", ")] as [string, string]]
          : []),
      ]
    : [
        ["Name", file.name],
        ["Kind", file.kind],
        ["Size", sizeOf(file.size)],
      ];
  return (
    <div className="flex flex-col gap-2">
      <button
        type="button"
        aria-expanded={open}
        aria-controls={id}
        onClick={() => setOpen(!open)}
        className="flex h-[30px] items-center gap-1 self-start text-meta text-ink-3 hover:text-ink-2"
      >
        {MAKE_WORDS.details}
        <Icon
          name="down"
          size="s"
          className={open ? "rotate-180 motion-reduce:transition-none" : undefined}
        />
      </button>
      <dl
        id={id}
        hidden={!open}
        className="m-0 grid grid-cols-[auto_1fr] gap-x-3 gap-y-1 text-meta"
      >
        {rows.map(([label, value]) => (
          <div key={label} className="contents">
            <dt className="text-ink-3">{label}</dt>
            <dd className="m-0 text-ink [overflow-wrap:anywhere]">{value}</dd>
          </div>
        ))}
      </dl>
    </div>
  );
}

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
  const opened = openFile(file);
  const download = async () => {
    setSaving(true);
    await downloadFile(sources, opened);
    setSaving(false);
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
      <CardMainKey disabled={saving || offline} onClick={() => void download()}>
        <Icon name="download" size="xs" />
        {MAKE_WORDS.download}
      </CardMainKey>
    </CardFoot>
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
