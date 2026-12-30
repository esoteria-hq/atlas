// Home's "Needs you": the first of the asks that pass the escalation gate, as a leaf. It opens its
// card over the row; settled, the next one takes its place.
import { isUrgentAlert } from "../../api/executions";
import { type Need, needCounts, needWords, useNeeds } from "../../api/needs";
import { SayHint } from "../../components/say";
import { Button } from "../../components/ui/button";
import { useNavigator } from "../../store/nav";
import { useCardAttention } from "../cards/use-card-attention";
import { AppPlate } from "../approvals";
import { needIcon, needLogo } from "../needs/need-marks";
import { NeedsList } from "../needs/NeedsList";
import { inkOf } from "../needs/NeedTile";
import { everyday, RowQuickActions, rowPreview } from "../needs/RowQuickActions";
import { LeafAdds } from "./home-leaf";
import { HomeSection } from "./home-parts";

/** How many of what waits stand in the stack; the rest are a press away, on Needs you. */
const DEEP = 6;

export function HomeNeeds({
  onShut,
  showMe,
}: {
  onShut: (open: (() => void) | null) => void;
  showMe: (() => void) | null;
}) {
  const navigator = useNavigator();
  const { items, shown, bothListsRead } = useNeeds();
  const escalated = shown
    .filter((need) => need.when === "now" && !need.heldBy)
    .sort(
      (a, b) =>
        Number(b.stops) - Number(a.stops) ||
        Number(b.kind === "unblock") - Number(a.kind === "unblock"),
    );
  if (escalated.length === 0) return null;
  const adds = (key: string) => {
    const need = escalated.find((one) => one.key === key);
    if (!need) return null;
    const { title, line, detail } = needWords(need);
    const about = [detail, line, rowPreview(need)].find((words) => words && !title.includes(words));
    return { fact: about || undefined, lead: logoOf(need), keys: <LeafKeys need={need} /> };
  };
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
      <LeafAdds value={adds}>
        <NeedsList items={escalated} first={DEEP} clampLetters startShut onShut={onShut} />
      </LeafAdds>
    </HomeSection>
  );
}

/** The app's logo, as its card and its place on Needs you wear it. */
function logoOf(need: Need) {
  const id = needLogo(need);
  return id ? <AppPlate id={id} light={inkOf(needIcon(need))} deep small /> : undefined;
}

/** What settles it from its leaf; where only its card can, a way to put it off and one to open
 * it. */
function LeafKeys({ need }: { need: Need }) {
  const work = need.from === "work" ? need.work : null;
  const attention = useCardAttention(work);
  if (everyday(need) || (work && (work.stuck?.fix === "try_again" || isUrgentAlert(work))))
    return <RowQuickActions need={need} />;
  return (
    <>
      {work && (
        <Button size="sm" variant="ghost" disabled={attention.busy} onClick={attention.notNow}>
          Not now
        </Button>
      )}
      <Button
        size="sm"
        variant="quiet"
        onClick={(event) =>
          event.currentTarget
            .closest(".home-leaf")
            ?.querySelector<HTMLElement>(".home-leaf-key")
            ?.click()
        }
      >
        Open
      </Button>
    </>
  );
}
