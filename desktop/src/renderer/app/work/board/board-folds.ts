// Which board shelves the user folded (A-R64): folded, a shelf is its label and count only. Kept for
// this sign-in with the page copy, per area and shelf, so a fold holds on the next visit. `Needs you`
// and `Atlas noticed` are the page's, not the board's, and never fold.
import { queryOptions, useQuery, useQueryClient } from "@tanstack/react-query";
import { createContext, use } from "react";
import { kept } from "../../../api/page-copy";

/** `<area>:<shelf>` for each folded shelf. */
export type Folds = Readonly<Record<string, true>>;

export const FOLDS_KEY = ["board-folds"] as const;

const foldsQuery = () =>
  queryOptions({
    queryKey: FOLDS_KEY,
    queryFn: ({ client }): Folds => client.getQueryData<Folds>(FOLDS_KEY) ?? {},
    ...kept,
    staleTime: Infinity,
  });

/** The area the board is drawn for, so each shelf's fold is kept per area. */
export const BoardAreaContext = createContext<string>("");

/** Whether this area's shelf `id` is folded, and the press that folds or opens it. */
export function useFold(id: string): [folded: boolean, toggle: () => void] {
  const area = use(BoardAreaContext);
  const key = `${area}:${id}`;
  const queries = useQueryClient();
  const folds = useQuery(foldsQuery()).data ?? {};
  const folded = folds[key] === true;
  const toggle = () => {
    const was = queries.getQueryData<Folds>(FOLDS_KEY) ?? {};
    const next: Folds = folded
      ? Object.fromEntries(Object.entries(was).filter(([one]) => one !== key))
      : { ...was, [key]: true };
    queries.setQueryData(FOLDS_KEY, next);
  };
  return [folded, toggle];
}
