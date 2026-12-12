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
      const claims = $claims.get();
      const previous = claims[replyId] ?? [];
      const owned = new Set(previous);
      const taken = new Set(
        Object.entries(claims)
          .filter(([id]) => id !== replyId)
          .flatMap(([, ids]) => ids),
      );
      const mine = files.filter(
        (f) =>
          f.replyId !== null && !storedIds.has(f.replyId) && !taken.has(f.id) && !owned.has(f.id),
      );
      if (mine.length > 0) {
        $claims.set({ ...claims, [replyId]: [...previous, ...mine.map((f) => f.id)] });
      }
      return mine;
    },
  };
}
