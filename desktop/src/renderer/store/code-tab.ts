// Whether the rail stands on Code: an empty chat page is then Code's own first page, where work
// starts from a repository. The rail says it (app/session/RailSessions.tsx); a folded rail draws no
// switch, so it leaves it as it was.
import { atom } from "nanostores";
import { useEffect } from "react";

export const $codeTab = atom(false);

export function usePublishCodeTab(code: boolean | null): void {
  useEffect(() => {
    if (code !== null) $codeTab.set(code);
  }, [code]);
}
