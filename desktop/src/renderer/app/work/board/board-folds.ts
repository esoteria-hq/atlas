// Which board shelves the user folded, kept per area and shelf for this sign-in with the page copy.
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

export const BoardAreaContext = createContext<string>("");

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
