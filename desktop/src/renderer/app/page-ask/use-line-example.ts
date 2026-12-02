// The one sentence a list's Atlas line offers (N1; .scratch/personal-suggestions/spec.md, decision
// 7): the page's first suggestion from Atlas (`page.suggest`), shown by its label and asking its
// whole question in a new chat, said or clicked; the page's fixed sentence while none has arrived
// or when the page earns none. Asked of Atlas on its own, as the ask box's suggestions are asked
// only once it opens. It asks the model, so with the model off there is none (R31), and while a
// card is lit its words are the screen's one invitation, so there is none either (P10).
import type { LineExample } from "../../components/page";
import { useModelOff } from "../../api/health";
import { usePlaceReports } from "../../api/suggestion-reports";
import { placeOf } from "../../api/page-ask";
import { useLitCard } from "../../store/lit-card";
import { useNavigator } from "../../store/nav";
import { startSession, useChatStores } from "../session";
import type { PageAskSpec } from "./page-asks";
import { useSuggestedAsks } from "./use-suggested-asks";

export function useLineExample(spec: PageAskSpec): LineExample | undefined {
  const { chat } = useChatStores();
  const navigator = useNavigator();
  const lit = useLitCard() !== null;
  const modelOff = useModelOff();
  const quiet = lit || modelOff;
  const [chip] = useSuggestedAsks(spec.page, { given: spec.asks, enabled: !quiet });
  // The suggestion offered is reported shown in the list's own place, and picked by click or voice.
  const pick = usePlaceReports(placeOf(spec.page), chip && !quiet ? [chip] : []);
  if (quiet) return undefined;
  if (chip) {
    const ask = (question: string) => void startSession(chat, navigator, question);
    return {
      words: chip.label,
      run: () => pick(chip, "click", ask),
      spoken: () => pick(chip, "voice", ask),
    };
  }
  const words = spec.example;
  return words ? { words, run: () => void startSession(chat, navigator, words) } : undefined;
}
