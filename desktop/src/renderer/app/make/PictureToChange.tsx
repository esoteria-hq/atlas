// The opened picture in Make: what is pinned on it, what Atlas added to it, how a change goes, and
// the box that changes it, all in one place.
import { useQuery, useQueryClient } from "@tanstack/react-query";
import type { ReactNode } from "react";
import type { ArtifactView } from "../../../contract/generated";
import { useEngine } from "../../api/engine-context";
import { chatOf } from "../../api/published-files";
import { Icon } from "../../components/icon";
import { Button } from "../../components/ui/button";
import { nextFrame } from "../../lib/timers";
import { useNow } from "../../lib/use-now";
import { type QueuedComment, ReviewCommentsTray } from "../files/ReviewCommentsTray";
import { StatusLine } from "../session";
import { leftOf, type Writing, writingOf } from "./asides";
import type { Changing } from "./change-piece";
import { useLastWords } from "./last-words";
import { MAKE_WORDS, SO_FAR_EVERY_MS, soFar } from "./make-words";
import { picturePartsQuery } from "./picture-parts";
import { focusPicture, PointedPicture } from "./PointedPicture";
import { sayRight, useUnsettled } from "./right-facts";

/** What the picture states that the user never said: each can be asked to go, or all be right. */
function NotGiven({
  lines,
  onTakeOut,
  onRight,
}: {
  lines: readonly string[];
  onTakeOut: (line: string) => void;
  onRight: () => void;
}) {
  return (
    <div data-not-given="" className="flex flex-wrap items-center gap-1.5 text-meta text-ink">
      <span>{MAKE_WORDS.notGiven(lines.length)}</span>
      {lines.map((line) => (
        <Button
          key={line}
          type="button"
          variant="quiet"
          size="sm"
          title={MAKE_WORDS.takeOutKey(line)}
          aria-label={MAKE_WORDS.takeOutKey(line)}
          onClick={() => onTakeOut(line)}
        >
          <span className="max-w-[170px] truncate">{line}</span>
          <Icon name="x" size="xs" />
        </Button>
      ))}
      <Button type="button" variant="ghost" size="sm" onClick={onRight}>
        {MAKE_WORDS.rightFacts(lines.length)}
      </Button>
    </div>
  );
}

/** The opened picture, what is pinned on it, and the box that changes it, all in one place. What
 * a change replaces keeps its room until the change is done, so the picture never moves. */
export function PictureToChange({
  file,
  comments,
  writing,
  onWriting,
  onComment,
  onRemove,
  onApply,
  changing,
  asks,
  notChanged,
  quiet,
  onOpenChat,
  onTakeOut,
  box,
}: {
  file: ArtifactView;
  comments: readonly QueuedComment[];
  writing: Writing | null;
  onWriting: (writing: Writing | null) => void;
  onComment: (comment: QueuedComment) => void;
  onRemove: (ids: ReadonlySet<string>) => void;
  onApply: () => void;
  changing: Changing | null;
  /** What the change waits on the user for, asked in its chat. */
  asks: string | null;
  notChanged: string | null;
  /** Another key than Apply is the one to press next. */
  quiet: boolean;
  onOpenChat: () => void;
  /** Asks, in the box that changes the picture, for a line of it to go. */
  onTakeOut: (line: string) => void;
  box: ReactNode;
}) {
  const now = useNow(SO_FAR_EVERY_MS);
  const said = useLastWords(chatOf(file), notChanged === MAKE_WORDS.notChanged);
  const queries = useQueryClient();
  const parts = useQuery(picturePartsQuery(useEngine(), file.id)).data;
  const notGiven = useUnsettled(chatOf(file), parts?.not_given ?? []);
  return (
    <div className="flex w-full min-w-0 flex-col items-center gap-4">
      <PointedPicture
        key={file.id}
        file={file}
        comments={comments}
        onComment={onComment}
        writing={writing}
        onWriting={onWriting}
        changing={changing}
      />
      <div className="flex w-full max-w-[640px] flex-col gap-2.5">
        <div className="flex min-h-[30px] flex-col justify-center gap-2">
          {(asks || (notChanged && !changing)) && (
            <p role="alert" className="m-0 flex items-center gap-2 text-meta text-ink">
              <span className="min-w-0 flex-1">{asks ?? `${notChanged} ${said ?? ""}`}</span>
              <Button variant="ghost" size="sm" className="flex-none" onClick={onOpenChat}>
                {MAKE_WORDS.openChat}
              </Button>
            </p>
          )}
          {asks ? null : changing ? (
            <StatusLine line={null} note={`${changing.line} · ${soFar(changing.startedAt, now)}`} />
          ) : comments.length > 0 ? (
            <ReviewCommentsTray
              numbered
              quiet={quiet}
              comments={comments}
              onEdit={(comment) => {
                for (const left of leftOf(writing)) onComment(left);
                onRemove(new Set([comment.id]));
                onWriting(writingOf(comment));
              }}
              onRemove={(id) => onRemove(new Set([id]))}
              onClear={() => onRemove(new Set(comments.map((comment) => comment.id)))}
              onApply={onApply}
            />
          ) : notGiven.length > 0 ? (
            !notChanged && (
              <NotGiven
                lines={notGiven}
                onTakeOut={onTakeOut}
                onRight={() => {
                  sayRight(queries, chatOf(file), notGiven);
                  nextFrame(focusPicture);
                }}
              />
            )
          ) : (
            !notChanged && (
              <p className="m-0 text-meta text-ink-3">
                {parts ? MAKE_WORDS.pointAtIt : MAKE_WORDS.pointAtPlace}
              </p>
            )
          )}
        </div>
        <div className={changing ? "invisible" : undefined}>{box}</div>
      </div>
    </div>
  );
}
