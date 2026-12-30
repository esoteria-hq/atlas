// The user's message (old Atlas `.you`): their words in an ink bubble, and their files.
import { type ReactNode, useState } from "react";
import { useChatExtras } from "../../api/chat-extras";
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
import { useFilesApi } from "../../api/published-files";
import { PictureViewer, type ViewedPicture, usePicture } from "../files/PictureViewer";
import { isPictureNamed, viewedPicture } from "../files/viewed-pictures";
import { SentCard } from "./AttachedCardView";
import { Bubble, ReactionPill } from "./bubble";
import { PrLinkCard } from "./PrLinkCard";
import { splitStandalonePrLinks } from "./pr-links";
import { drawsPicture, sizeOf } from "../../lib/extras-words";
import { MessageEditor } from "./MessageEditor";
import { useBoxHandles } from "./box-handle";
import { normalizeQuotedText, type QuotedReply, splitLeadingQuote } from "./quote-reply";
import { usePaneToggle, useSessionId } from "../side-pane/pane-toggle";
import { usePaneShowing } from "../../store/side-pane";

export function RepMessageView({
  message,
  canAct,
  editing,
  onEditing,
  onEdit,
  onQuote,
  onResend,
  onDelete,
}: {
  message: RepMessage;
  canAct: boolean;
  editing: boolean;
  onEditing: (editing: boolean) => void;
  onEdit: (text: string) => boolean;
  onQuote?: ((quote: QuotedReply) => void) | undefined;
  onResend?: (() => void) | undefined;
  onDelete?: (() => void) | undefined;
}) {
  const [arrives] = useState(message.messageId === null);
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
  const { quote, body } = splitLeadingQuote(message.text);
  const splitBody = splitStandalonePrLinks(quote !== null ? body : message.text);
  const prTargets = splitBody.filter((part) => part.kind === "pr").map((part) => part.target);
  const textWithoutPrs = splitBody
    .filter((part) => part.kind === "text")
    .map((part) => part.text)
    .join("\n")
    .trim();
  const bubbleText =
    prTargets.length === 0
      ? message.text
      : quote !== null
        ? textWithoutPrs
          ? `> ${quote.split("\n").join("\n> ")}\n\n${textWithoutPrs}`
          : `> ${quote.split("\n").join("\n> ")}`
        : textWithoutPrs;
  return (
    <article
      data-role="rep"
      data-message={message.id}
      {...place}
      className={cn(
        "group/you flex max-w-[min(90%,560px)] flex-col items-end self-end",
        arrives && "lands",
      )}
    >
      <div className="flex min-w-0 flex-col items-end gap-1.5">
        {message.card && <SentCard card={message.card} />}
        <SentFiles files={message.files} />
        <div
          className={cn(
            "flex min-w-0 gap-1",
            paneShowing ? "flex-col-reverse items-end" : "items-center",
          )}
        >
          <div
            ref={barRef}
            role="toolbar"
            aria-label="Message actions"
            onKeyDown={barKeys}
            onFocus={barFocus}
            className="flex flex-none items-center gap-0.5 opacity-0 transition-opacity duration-150 group-focus-within/you:opacity-100 group-hover/you:opacity-100"
          >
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
            {Boolean(onQuote && message.text.trim()) && (
              <Button
                variant="faint"
                size="icon-sm"
                aria-label="Reply"
                title="Reply"
                onClick={() => {
                  const { body } = splitLeadingQuote(message.text);
                  const text = normalizeQuotedText(body || message.text);
                  if (text) onQuote?.({ messageId: message.id, role: "rep", text });
                }}
              >
                <Icon name="chat" size="xs" />
              </Button>
            )}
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
          {bubbleText.trim() ? (
            <Bubble>{bubbleText}</Bubble>
          ) : prTargets.length > 0 ? (
            <div className="flex w-full max-w-[440px] flex-col gap-1.5">
              {prTargets.map((target, index) => (
                <PrLinkCard key={`${target.url}-${index}`} target={target} />
              ))}
            </div>
          ) : null}
        </div>
        {bubbleText.trim() !== "" && prTargets.length > 0 && (
          <div className="flex w-full max-w-[440px] flex-col gap-1.5">
            {prTargets.map((target, index) => (
              <PrLinkCard key={`${target.url}-${index}`} target={target} />
            ))}
          </div>
        )}
        {message.delivery && (
          <DeliveryStatus delivery={message.delivery} onResend={onResend} onDelete={onDelete} />
        )}
        {message.reaction && <ReactionPill emoji={message.reaction} />}
      </div>
    </article>
  );
}

export function DeliveryStatus({
  delivery,
  onResend,
  onDelete,
}: {
  delivery: NonNullable<RepMessage["delivery"]>;
  onResend?: (() => void) | undefined;
  onDelete?: (() => void) | undefined;
}) {
  switch (delivery.state) {
    case "queued":
      return (
        <div className="flex flex-wrap items-center justify-end gap-2 text-faint text-ink-3">
          <span role="status">Sent while offline · Will send when back online</span>
          {onDelete && (
            <Button type="button" variant="link" size="sm" onClick={onDelete}>
              Cancel
            </Button>
          )}
        </div>
      );
    case "retrying":
      return (
        <div className="flex items-center justify-end gap-1.5 text-faint text-ink-3">
          <span role="status">Retrying send…</span>
        </div>
      );
    case "failed": {
      const detail = delivery.error.trim();
      return (
        <div className="flex flex-wrap items-center justify-end gap-2 text-faint">
          <span role="alert" className="text-ink-2">
            <span>Failed to send</span>
            {detail && (
              <>
                {" · "}
                <span>{detail}</span>
              </>
            )}
          </span>
          {onResend && (
            <Button
              type="button"
              variant="link"
              size="sm"
              aria-label="Resend message"
              onClick={onResend}
            >
              Resend
            </Button>
          )}
          {onDelete && (
            <Button
              type="button"
              variant="link"
              size="sm"
              aria-label="Delete message"
              onClick={onDelete}
            >
              Delete
            </Button>
          )}
        </div>
      );
    }
    default: {
      const _exhaustive: never = delivery;
      return _exhaustive;
    }
  }
}

export function SentFiles({ files }: { files: MessageFile[] }) {
  const pictures = useSentPictures(files);
  const boxHandles = useBoxHandles();
  const takesFiles = useChatExtras().messageFiles;
  const canMarkup = boxHandles !== null && takesFiles;
  const [viewing, setViewing] = useState<{ at: number; mode: "view" | "markup" } | null>(null);
  const view = (file: MessageFile, mode: "view" | "markup" = "view") => {
    const at = pictures.findIndex((each) => each.file === file);
    return at < 0 ? null : () => setViewing({ at, mode });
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
              <Thumbnail
                picture={picture}
                onOpen={() => view(file, "view")?.()}
                onMarkup={canMarkup ? () => view(file, "markup")?.() : undefined}
              />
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
              <SentFileChip file={file} onView={view(file, "view")} />
            </li>
          ))}
        </ul>
      )}
      {viewing !== null && (
        <PictureViewer
          pictures={pictures.map(({ picture }) => picture)}
          at={viewing.at}
          initialMode={viewing.mode}
          onClose={() => setViewing(null)}
        />
      )}
    </>
  );
}

const isSentPicture = (file: MessageFile): file is MessageFile & { id: string } =>
  file.id !== null && drawsPicture(file.mediaType);

function useSentPictures(files: MessageFile[]): { file: MessageFile; picture: ViewedPicture }[] {
  const engine = useEngine();
  const filesApi = useFilesApi();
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
    return [{ file, picture: viewedPicture(filesApi, { id, name: file.name }) }];
  });
}

function Thumbnail({
  picture,
  onOpen,
  onMarkup,
}: {
  picture: ViewedPicture;
  onOpen: () => void;
  onMarkup?: (() => void) | undefined;
}) {
  const { attach, bytes } = usePicture(picture);
  return (
    <div className="group relative">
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
      {onMarkup && (
        <div className="absolute top-1.5 right-1.5 opacity-0 transition-opacity group-hover:opacity-100 group-focus-within:opacity-100">
          <Button
            type="button"
            variant="quiet"
            size="icon-sm"
            aria-label={`Mark up ${picture.name}`}
            title={`Mark up ${picture.name}`}
            onClick={onMarkup}
          >
            <Icon name="pen" size="xs" />
          </Button>
        </div>
      )}
    </div>
  );
}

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
        open && "shadow-[inset_0_0_0_1px_var(--color-ink)]",
      )}
    >
      {children}
    </button>
  );
}
