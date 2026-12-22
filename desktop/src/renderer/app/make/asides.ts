// What the user has said of each piece and not sent, and the change to it under way. It lasts as
// long as the window, so closing a piece, leaving Make or changing another piece loses none of it.
import { useStore } from "@nanostores/react";
import { type QueryClient, useQueryClient } from "@tanstack/react-query";
import { atom, type WritableAtom } from "nanostores";
import type { QueuedComment } from "../files/ReviewCommentsTray";
import type { Changing } from "./change-piece";
import { MAKE_WORDS } from "./make-words";
import type { Spot } from "./picture-parts";

/** A comment being written on a version of a picture: where, on what, and its words so far. */
export interface Writing extends Spot {
  readonly file: string;
  readonly part: string;
  readonly note: string;
  /** The queued comment it was, when one is being written anew: left without words, it is that. */
  readonly was?: QueuedComment;
}

interface Aside {
  readonly comments: readonly QueuedComment[];
  readonly writing: Writing | null;
  readonly words: string;
  /** Why the last change brought nothing, until something else is said. */
  readonly notChanged: string | null;
  readonly changing: Changing | null;
}

export const NOTHING_SAID: Aside = {
  comments: [],
  writing: null,
  words: "",
  notChanged: null,
  changing: null,
};

type Asides = Readonly<Record<string, Aside>>;

const kept = new WeakMap<QueryClient, WritableAtom<Asides>>();

function asidesOf(queries: QueryClient): WritableAtom<Asides> {
  const found = kept.get(queries) ?? atom<Asides>({});
  kept.set(queries, found);
  return found;
}

export const useAsides = (): Asides => useStore(asidesOf(useQueryClient()));

export function editAside(
  queries: QueryClient,
  piece: string,
  edit: (was: Aside) => Partial<Aside>,
): void {
  const all = asidesOf(queries);
  const was = all.get()[piece] ?? NOTHING_SAID;
  all.set({ ...all.get(), [piece]: { ...was, ...edit(was) } });
}

/** Atlas has the message that asks for the change. */
export const changeLanded = (queries: QueryClient, change: Changing): void =>
  editAside(queries, change.piece, (was) =>
    was.changing?.id === change.id ? { changing: { ...was.changing, landedAt: Date.now() } } : {},
  );

/** The change is over: its version came. */
export const changeCame = (queries: QueryClient, change: Changing): void =>
  editAside(queries, change.piece, (was) =>
    was.changing?.id === change.id ? { changing: null } : {},
  );

/** The change brought nothing: what was asked is back where it was said. */
export const giveBack = (queries: QueryClient, change: Changing, why = ""): void =>
  editAside(queries, change.piece, (was) =>
    was.changing?.id === change.id
      ? {
          changing: null,
          comments: [...change.comments, ...was.comments],
          words: was.words || change.words,
          notChanged: why || MAKE_WORDS.notChanged,
        }
      : {},
  );

/** The comment as it is queued. */
export const commentOf = ({ file, x, y, part, note }: Writing): QueuedComment => ({
  id: crypto.randomUUID(),
  targetLabel: part || MAKE_WORDS.thisSpot,
  snippet: "",
  note: note.trim(),
  payload: { kind: "picture", file_id: file, x, y, part, note: note.trim() },
});

/** A queued comment opened again to be written anew. */
export const writingOf = (was: QueuedComment): Writing | null =>
  was.payload.kind === "picture"
    ? {
        file: was.payload.file_id,
        x: was.payload.x,
        y: was.payload.y,
        part: was.payload.part ?? "",
        note: was.payload.note,
        was,
      }
    : null;

/** What a comment being written comes to when the user turns to something else: queued with its
 * words, or as it was before it was opened again; nothing when it never had any. */
export const leftOf = (writing: Writing | null): readonly QueuedComment[] => {
  if (writing?.note.trim()) return [commentOf(writing)];
  return writing?.was ? [writing.was] : [];
};

/** Whether a comment is about the version shown: one pinned on a picture is on that version. */
export const isOn =
  (file: string | null) =>
  ({ payload }: QueuedComment): boolean =>
    payload.kind !== "picture" || payload.file_id === file;
