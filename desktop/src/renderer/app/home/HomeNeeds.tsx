// Home's "Holding Atlas's work up" (Akash 2026-10-30 D3 and 2026-10-31 Q1): not a second Needs
// you, only the asks that pass the escalation gate, the same rule that rings a notice and sets the
// red number. Today that is the Now group (Atlas's work is paused on it), what unblocks a run
// first; a deadline today and money at risk join it once the engine sends those fields. One open
// as its own card, the next a line, the rest on Needs you. Nothing escalated: no section. On a
// window under 840 px tall on arrival (N4) nothing is open: each is a 44 px row, opening in place by
// a click, Return or the spoken "Show me", which the label line prints. A resize after arrival
// changes only how many rows show (R73).
import { needCounts, useNeeds } from "../../api/needs";
import { SayHint } from "../../components/say";
import { useShortWindow } from "../../lib/use-window-height";
import { useNavigator } from "../../store/nav";
import { NeedsList } from "../needs/NeedsList";
import { HomeSection } from "./home-parts";

export function HomeNeeds({
  onShut,
  showMe,
}: {
  /** Told how to open the first row while the list is shut (null once something is open). */
  onShut: (open: (() => void) | null) => void;
  /** Home's invitation is "Show me": it opens the first row (R74). */
  showMe: (() => void) | null;
}) {
  const navigator = useNavigator();
  const { items, shown, loaded } = useNeeds();
  const short = useShortWindow();
  // What stops Atlas, never a card a blocker holds: that one is on Needs you, under its blocker (R70).
  // The card just dismissed keeps its place while it asks why.
  const escalated = shown
    .filter((need) => need.when === "now" && !need.heldBy)
    .sort((a, b) => Number(b.kind === "unblock") - Number(a.kind === "unblock"));
  if (!escalated.length) return null;
  return (
    <HomeSection
      anchor="holding-up"
      label="Stopping Atlas"
      // The page's one label in ink behind the pause mark, as Needs you's Now says it (R59, R70).
      tone="stopped"
      // R117 (D2): `All` alone until the read it counts has answered, then its number once.
      more={{
        label: loaded ? `All ${needCounts(items).all}` : "All",
        go: () => navigator.go("approvals"),
      }}
      // Drawn while the list is shut, whatever the window's height (R73) and at every width (R74):
      // on a narrow column "Hold" and "and say" give way first, the keycaps and the phrase stay.
      hint={
        showMe && (
          <SayHint
            say={[{ words: "Show me", run: showMe, effect: "goes", doing: "Opening it" }]}
            className="flex-nowrap text-faint whitespace-nowrap @max-[440px]:[&_[data-say-and]]:sr-only @max-[440px]:[&_[data-say-lead]]:sr-only"
          />
        )
      }
    >
      <NeedsList
        // The window's height on arrival decides once whether the list starts shut; a resize after
        // opens, shuts, remounts and animates nothing, only how many rows show follows it (R73).
        items={escalated}
        first={short ? 3 : 2}
        clampLetters
        startShut={short}
        onShut={onShut}
      />
    </HomeSection>
  );
}
