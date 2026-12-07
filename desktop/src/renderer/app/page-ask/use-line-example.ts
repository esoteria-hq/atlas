// The one sentence a list's Atlas line offers: Atlas's first suggestion, else the page's own.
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
