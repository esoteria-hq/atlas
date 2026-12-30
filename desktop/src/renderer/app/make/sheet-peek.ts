// A sheet's own rows, for the tiles that show it as itself.
import type { FilesApi } from "../../api/files";

interface PeekSheet {
  rows: string[][];
  truncated: boolean;
}

/** A sheet's rows from the engine (`artifact.sheets`); a CSV kept as text may answer none. */
export const sheetQuery = (files: Pick<FilesApi, "fileSheets">, id: string) => ({
  queryKey: ["board-sheet", id] as const,
  queryFn: async (): Promise<PeekSheet | null> => {
    const { sheets } = await files.fileSheets(id);
    const first = sheets[0];
    return first ? { rows: first.rows, truncated: first.truncated } : null;
  },
  staleTime: 5 * 60_000,
});
