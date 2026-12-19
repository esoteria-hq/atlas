// The say phrases the shell shows on every screen but a takeover: each page's name, opening it.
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
      { words: "Approvals", doing: "Opening Needs you", run: () => navigator.go("approvals") },
      { words: "Rolodex", doing: "Opening People", run: () => navigator.go("rolodex") },
      { words: "What Atlas did", doing: "Opening Activity", run: () => navigator.go("trail") },
    ]);
    return hideShellPhrases;
  }, [takeover, navigator]);
}
