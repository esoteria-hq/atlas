// Home's "Needs you": only the asks that pass the escalation gate, three at most.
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
  onShut: (open: (() => void) | null) => void;
  showMe: (() => void) | null;
}) {
  const navigator = useNavigator();
  const { items, shown, bothListsRead } = useNeeds();
  const short = useShortWindow();
  const escalated = shown
    .filter((need) => need.when === "now" && !need.heldBy)
    .sort(
      (a, b) =>
        Number(b.stops) - Number(a.stops) ||
        Number(b.kind === "unblock") - Number(a.kind === "unblock"),
    );
  if (!escalated.length) return null;
  return (
    <HomeSection
      anchor="holding-up"
      label="Needs you"
      tone="stopped"
      more={{
        label: bothListsRead ? `All ${needCounts(items).all}` : "All",
        go: () => navigator.go("approvals"),
      }}
      hint={
        showMe && (
          <SayHint
            say={[{ words: "Show me", run: showMe, effect: "goes", doing: "Opening it" }]}
            className="flex-nowrap text-faint whitespace-nowrap @max-[440px]:[&_[data-say-and]]:sr-only @max-[440px]:[&_[data-say-lead]]:sr-only"
          />
        )
      }
    >
      <NeedsList items={escalated} first={3} clampLetters startShut={short} onShut={onShut} />
    </HomeSection>
  );
}
