// Settings › What Atlas brings you, as the engine serves it (`bringing.read`): the level, the hours
// and the number a day, the standing checks, the Preferences, what Atlas noticed and this week.
// Every change goes under a request key (`engine.once`) and answers the whole page as it now
// reads, which replaces what the window holds; a change Atlas didn't take throws with its words.
import { queryOptions, useQuery, useQueryClient } from "@tanstack/react-query";
import { AlreadyDone, type EngineClient } from "../../shared/engine-client";
import type { BringingPage, RpcMethods } from "../../contract/generated";
import { useEngine } from "./engine-context";
import { kept } from "./page-copy";

export const BRINGING_KEY = ["bringing"] as const;

export type BringingLevel = BringingPage["level"];
export type WritingHours = NonNullable<BringingPage["hours"]>;

const bringingQuery = (engine: EngineClient) =>
  queryOptions({
    queryKey: BRINGING_KEY,
    queryFn: () => engine.request("bringing.read", {}),
    ...kept,
  });

export function useBringing() {
  return useQuery(bringingQuery(useEngine()));
}

/** The page's changes, each named by its method. */
type Change =
  | "bringing.set_level"
  | "bringing.set_writing_first"
  | "bringing.add_check"
  | "bringing.remove_check"
  | "bringing.remove_lesson"
  | "bringing.correct_lesson"
  | "bringing.undo";

/** Makes one change and keeps the page as the engine answers (read again when it was made before
 * and its answer is gone); throws when it wasn't made. */
export function useBringingChange() {
  const engine = useEngine();
  const queries = useQueryClient();
  return async <M extends Change>(method: M, params: RpcMethods[M]["params"]): Promise<void> => {
    const page = await engine.once(method, params);
    if (page instanceof AlreadyDone)
      await queries.invalidateQueries({ queryKey: BRINGING_KEY, exact: true });
    else queries.setQueryData<BringingPage>(BRINGING_KEY, page);
  };
}
