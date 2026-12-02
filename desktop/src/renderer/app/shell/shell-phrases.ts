// The say phrases the shell shows on every screen but a takeover (store/say.ts): each page's name as
// the rail and ⌘K name it, opening it ("open Needs you", "go to the Rolodex", or just "Routines"),
// and Needs you's old name, Approvals. Said, each goes at once; a page's own phrase with the same
// words comes first. Only a page's name opens a page: a question ("What did you do today?") is no
// phrase here, so it is asked like any other words (ESO-159).
import { useEffect } from "react";
import { useNavigator } from "../../store/nav";
import { hideShellPhrases, showShellPhrases } from "../../store/say";
import { EVERY_PAGE } from "./nav";

export function useShellPhrases(takeover: boolean) {
  const navigator = useNavigator();
  useEffect(() => {
    if (takeover) return;
    showShellPhrases([
      ...EVERY_PAGE.map((page) => ({
        words: page.label,
        doing: `Opening ${page.label}`,
        run: () => navigator.go(page.section),
      })),
      // Needs you's old name is still heard (ESO-101).
      { words: "Approvals", doing: "Opening Needs you", run: () => navigator.go("approvals") },
    ]);
    return hideShellPhrases;
  }, [takeover, navigator]);
}
