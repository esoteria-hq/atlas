// The files each live answer made without naming them on a MEDIA: line. A live answer's id is the
// window's own (its stored id comes only when the session is read again), so as it finishes it
// claims the session's files that no stored answer and no earlier answer has; answers finish one
// at a time, so each keeps its own. A file kept on no answer (a coding job's screenshots, kept at
// its end) is no answer's, live or read again.
import { atom, type ReadableAtom } from "nanostores";

/** A published file as claiming sees it: its id, and the stored answer it was made in. */
interface Claimable {
  id: string;
  replyId: string | null;
}

export interface MadeFiles {
  /** File ids, by the live answer that claimed them. */
  $claims: ReadableAtom<Readonly<Record<string, readonly string[]>>>;
  /** `replyId` claims the `files` made on an answer that no stored answer (`storedIds`) and no
   * other live answer has; it gives them back. */
  claim<F extends Claimable>(
    replyId: string,
    files: readonly F[],
    storedIds: ReadonlySet<string>,
  ): F[];
}

export function createMadeFiles(): MadeFiles {
  const $claims = atom<Readonly<Record<string, readonly string[]>>>({});
  return {
    $claims,
    claim(replyId, files, storedIds) {
      const taken = new Set(Object.values($claims.get()).flat());
      const mine = files.filter(
        (f) => f.replyId !== null && !storedIds.has(f.replyId) && !taken.has(f.id),
      );
      $claims.set({ ...$claims.get(), [replyId]: mine.map((f) => f.id) });
      return mine;
    },
  };
}
