// The files each live answer made without naming them on a MEDIA: line, claimed as it finishes.
import { atom, type ReadableAtom } from "nanostores";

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
