// A Rolodex page's top notice and primary action: keep the top banner only for urgent notices.
import type { ReactNode } from "react";
import type { RolodexPage } from "../../api/rolodex-pages";
import type { LineAct } from "../../components/page";
import type { SaidAs } from "../../store/say";
import type { PageAction } from "../page-ask/PageAnswers";
import { isCold } from "../rolodex";

export interface PageFacts {
  page: RolodexPage;
  short: string;
  now: number;
  zone: string | undefined;
}

export interface PageMoves {
  doIt: (what: string) => void;
}

const SAID = {
  "Draft a check-in": { effect: "goes", doing: "Drafting a check-in" },
} as const satisfies Record<string, SaidAs>;

const headerAction = (label: keyof typeof SAID, run: () => void): PageAction => ({
  label,
  run,
  ...SAID[label],
});

type Line = { text: ReactNode | null; acts: LineAct[]; action?: PageAction };

export function pageLine(facts: PageFacts, moves: PageMoves): Line {
  const { page, short, now, zone } = facts;
  const { entry } = page;
  const live = page.owes.filter((owed) => !owed.lapsed);
  const yours = live.find((owed) => owed.who === "user");
  const lapsed = page.owes.find((owed) => owed.who === "user" && owed.lapsed);

  // What the user owes stands at now with its own key.
  const action =
    !yours && (lapsed || isCold(entry, now, zone))
      ? headerAction("Draft a check-in", () => moves.doIt("Draft a check-in"))
      : undefined;

  if (entry.left_out) {
    return {
      text: (
        <>
          <b>Left out of every draft:</b>{" "}
          {entry.left_out === "them" ? `${short} asked not to be written to` : "as you said"}.
        </>
      ),
      acts: [],
    };
  }
  return { text: null, acts: [], ...(action !== undefined ? { action } : {}) };
}
