// What Atlas suggests asking on each kind of page in a test (the sources' `suggestAsks`, as
// `page.suggest` answers): the suggestions given for the page's kind, none for any other, each
// page asked noted in `asked`.
import type { AskChip, PageRef, SuggestAsks } from "../../src/renderer/api/page-ask";

export function atlasSuggests(byKind: Record<string, readonly AskChip[]>) {
  const asked: PageRef[] = [];
  const suggestAsks: SuggestAsks = async (page) => {
    asked.push(page);
    return byKind[page.kind] ?? [];
  };
  return { asked, suggestAsks };
}

/** What Atlas suggests on the Calendar, one of them cut short where it shows. */
export const CALENDAR_SUGGESTS = atlasSuggests({
  calendar: [
    { icon: "cal", label: "What's on today?", ask: "What's on today?" },
    {
      icon: "people",
      label: "When did I last meet…?",
      ask: "When did I last meet someone I name?",
    },
  ],
}).suggestAsks;
