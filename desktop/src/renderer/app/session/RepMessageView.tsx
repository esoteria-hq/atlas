// The rep's message (old Atlas `.you`): their words in an ink bubble on the right, the files they
// sent with it under it: a picture the app draws as itself, anything else as a chip; every picture,
// a HEIC or TIFF chip too, opens large (PictureViewer.tsx). Pointing at it shows its keys to the left of the words, as Grok Bot's
// do, so no row under it pushes Atlas's answer down (developer, 2026-11-04): Edit, which turns it
// into an editor, Copy, and Send again, the same arrow as an answer's Ask it again. An edit or a
// send again has Atlas answer it, with the same files, in place of everything after it. A message
// the engine doesn't have yet, or compression compacted, can't be edited or sent again.
import { type ReactNode, useState } from "react";
import { useEngine } from "../../api/engine-context";
import { shownOf } from "../../api/engine-reads";
import { readMessageFile } from "../../api/message-file-bytes";
import { sentFileId } from "../../api/sent-file-sources";
import { CopyKey } from "../../components/copy-key";
import { Icon } from "../../components/icon";
import { useToolbar } from "../../components/use-toolbar";
import { usePlace } from "../../components/long-list";
import { Button } from "../../components/ui/button";
import type { RepMessage } from "../../store/chat";
import type { MessageFile } from "../../store/chat-files";
import type { PaneFile } from "../../store/side-pane";
import { cn } from "../../lib/utils";
import { useSources } from "../../api/sources";
import { PictureViewer, type ViewedPicture, usePicture } from "../files/PictureViewer";
import { isPictureNamed, viewedPicture } from "../files/viewed-pictures";
import { Bubble, ReactionPill } from "./bubble";
import { drawsPicture, sizeOf } from "./extras-words";
import { MessageEditor } from "./MessageEditor";
import { usePaneToggle, useSessionId } from "../side-pane/pane-toggle";
import { usePaneShowing } from "../../store/side-pane";

export function RepMessageView({
  message,
  canAct,
  editing,
  onEditing,
  onEdit,
}: {
  message: RepMessage;
  /** Edits can go now: connected, the session loaded and no run going. */
  canAct: boolean;
  editing: boolean;
  onEditing: (editing: boolean) => void;
  /** False when the edit couldn't go; the editor then stays open. */
  onEdit: (text: string) => boolean;
}) {
  // Beside the words the keys take the narrow chat's width while the pane shows (the user,
  // 2026-11-06): they step aside until it closes.
  const paneShowing = usePaneShowing(useSessionId());
  const { ref: barRef, onKeyDown: barKeys, onFocus: barFocus } = useToolbar<HTMLDivElement>();
  const place = usePlace();
  if (editing) {
    return (
      <article data-role="rep" data-message={message.id} {...place} className="self-stretch">
        <MessageEditor
          text={message.text}
          canSend={canAct}
          onSend={(text) => {
            const sent = onEdit(text);
            if (sent) onEditing(false);
            return sent;
          }}
          onCancel={() => onEditing(false)}
        />
      </article>
    );
  }
  const editable = message.messageId !== null && !message.compacted;
  return (
    <article
      data-role="rep"
      data-message={message.id}
      {...place}
      className="group/you flex max-w-[90%] flex-col items-end self-end"
    >
      <div className="flex min-w-0 flex-col items-end gap-1.5">
        {/* What the rep sent sits above their words, as it did where they typed it. */}
        <SentFiles files={message.files} />
        <div className="flex min-w-0 items-center gap-1">
          {!paneShowing && (
            // One Tab stop for the message's keys; the arrows move between them (R28).
            <div
              ref={barRef}
              role="toolbar"
              aria-label="Message actions"
              onKeyDown={barKeys}
              onFocus={barFocus}
              className="flex flex-none items-center gap-0.5 opacity-0 transition-opacity duration-150 group-focus-within/you:opacity-100 group-hover/you:opacity-100"
            >
              {/* Edit and Send again keep their places while the message is on its way, hidden
                until the engine has it: added later, they narrowed the bubble beside them and
                its words jumped (live 2026-11-06). */}
              <Button
                variant="faint"
                size="icon-sm"
                className={cn(!editable && "invisible")}
                aria-hidden={!editable || undefined}
                aria-label="Edit message"
                title="Edit message"
                disabled={!canAct || !editable}
                onClick={() => onEditing(true)}
              >
                <Icon name="pen" size="xs" />
              </Button>
              <CopyKey text={message.text} />
              <Button
                variant="faint"
                size="icon-sm"
                className={cn(!editable && "invisible")}
                aria-hidden={!editable || undefined}
                aria-label="Send again"
                title="Send again"
                disabled={!canAct || !editable}
                onClick={() => onEdit(message.text)}
              >
                <Icon name="undo" size="xs" />
              </Button>
            </div>
          )}
          <Bubble>{message.text}</Bubble>
        </div>
        {message.reaction && <ReactionPill emoji={message.reaction} />}
      </div>
    </article>
  );
}

/** The files sent with a message, including a clarification during Atlas's reply: the pictures the
 * app draws as themselves, the rest as chips. Every picture, a HEIC or TIFF chip too, opens large
 * in one viewer, with ‹ › to the message's other pictures. */
export function SentFiles({ files }: { files: MessageFile[] }) {
  const pictures = useSentPictures(files);
  const [viewing, setViewing] = useState<number | null>(null);
  const view = (file: MessageFile) => {
    const at = pictures.findIndex((each) => each.file === file);
    return at < 0 ? null : () => setViewing(at);
  };
  const drawn = pictures.filter(({ file }) => isSentPicture(file));
  const others = files.filter((file) => !isSentPicture(file));
  return (
    <>
      {drawn.length > 0 && (
        <ul
          aria-label="Pictures you sent"
          className="m-0 flex list-none flex-wrap justify-end gap-1.5 p-0"
        >
          {drawn.map(({ file, picture }) => (
            <li key={picture.key}>
              <Thumbnail picture={picture} onOpen={() => view(file)?.()} />
            </li>
          ))}
        </ul>
      )}
      {others.length > 0 && (
        <ul
          aria-label="Files you sent"
          className="m-0 flex list-none flex-wrap justify-end gap-1.5 p-0"
        >
          {others.map((file, index) => (
            <li key={file.id ?? index}>
              <SentFileChip file={file} onView={view(file)} />
            </li>
          ))}
        </ul>
      )}
      {viewing !== null && (
        <PictureViewer
          pictures={pictures.map(({ picture }) => picture)}
          at={viewing}
          onClose={() => setViewing(null)}
        />
      )}
    </>
  );
}

const isSentPicture = (file: MessageFile): file is MessageFile & { id: string } =>
  file.id !== null && drawsPicture(file.mediaType);

/** The pictures among a message's files once the engine has them, in the order sent: one the app
 * draws read as itself, a HEIC or TIFF as the engine draws it. */
function useSentPictures(files: MessageFile[]): { file: MessageFile; picture: ViewedPicture }[] {
  const engine = useEngine();
  const sources = useSources();
  const sessionId = useSessionId();
  if (sessionId === null) return [];
  return files.flatMap((file) => {
    if (file.id === null) return [];
    if (drawsPicture(file.mediaType)) {
      const fileId = file.id;
      const picture: ViewedPicture = {
        key: `message-file:${fileId}`,
        name: file.name,
        mediaType: file.mediaType,
        read: () => readMessageFile(engine, sessionId, fileId),
      };
      return [{ file, picture }];
    }
    if (!isPictureNamed(file.name)) return [];
    const id = sentFileId({ sessionId, fileId: file.id, size: file.size, name: file.name });
    return [{ file, picture: viewedPicture(sources, { id, name: file.name }) }];
  });
}

function Thumbnail({ picture, onOpen }: { picture: ViewedPicture; onOpen: () => void }) {
  const { attach, bytes } = usePicture(picture);
  return (
    <button
      data-raw="tile"
      type="button"
      aria-label={`Open ${picture.name}`}
      onClick={onOpen}
      className="block overflow-hidden rounded-paper bg-well shadow-[inset_0_0_0_1px_var(--color-hair)]"
    >
      {bytes ? (
        <img
          ref={attach}
          alt={picture.name}
          className="block max-h-[180px] max-w-[260px] object-contain"
        />
      ) : (
        <span className="block h-[120px] w-[160px]" />
      )}
    </button>
  );
}

/** A file the rep sent that the app doesn't draw as a picture: a chip that opens a HEIC or TIFF
 * large (`onView`), opens another file beside the chat when the pane can show it (a PDF, words, a
 * workbook's sheets), else just its name and size. */
function SentFileChip({ file, onView }: { file: MessageFile; onView: (() => void) | null }) {
  const sessionId = useSessionId();
  const chip =
    "flex min-w-0 items-center gap-1.5 rounded-paper bg-paper-2 px-2.5 py-1 text-faint text-ink-2 shadow-[inset_0_0_0_1px_var(--color-hair-2)]";
  const words = (
    <>
      <Icon name="file" size="xs" />
      <span className="max-w-[24ch] truncate">{file.name}</span>
      <span className="text-ink-3">{sizeOf(file.size)}</span>
    </>
  );
  if (onView) {
    return (
      <button
        data-raw="tile"
        type="button"
        aria-label={`Open ${file.name}`}
        onClick={onView}
        className={cn(chip, "cursor-pointer hover:text-ink")}
      >
        {words}
      </button>
    );
  }
  if (file.id === null || sessionId === null || !shownOf(file.name))
    return <span className={chip}>{words}</span>;
  return (
    <OpeningChip
      className={chip}
      item={{
        kind: "file",
        id: sentFileId({ sessionId, fileId: file.id, size: file.size, name: file.name }),
        name: file.name,
      }}
    >
      {words}
    </OpeningChip>
  );
}

function OpeningChip({
  item,
  className,
  children,
}: {
  item: PaneFile;
  className: string;
  children: ReactNode;
}) {
  const { open, toggle } = usePaneToggle(item);
  return (
    <button
      type="button"
      aria-label={`${open ? "Hide" : "Open"} ${item.name}`}
      onClick={toggle}
      className={cn(
        className,
        "cursor-pointer hover:text-ink",
        open && "shadow-[inset_0_0_0_1px_var(--color-grow-line)]",
      )}
    >
      {children}
    </button>
  );
}
