// What Atlas suggests asking on the preview's pages (`page.suggest`), as the engine's model would
// from what each page shows: a few asks naming the people, meetings and deals on the page, none
// where nothing earns one.
import type { PageSuggestion, SuggestedPage } from "../src/contract/generated";

/** The value after "<label>: " on the first line that has it. */
const valueOf = (page: SuggestedPage, label: string) =>
  page.lines.find((line) => line.startsWith(`${label}: `))?.slice(label.length + 2);

export function previewSuggestions(page: SuggestedPage): PageSuggestion[] {
  const first = page.title.split(" ")[0] ?? "them";
  switch (page.kind) {
    case "person": {
      const deal = valueOf(page, "Deal");
      return [
        {
          icon: "chat",
          label: `What did ${first} ask for last?`,
          ask: `What did ${first} ask for last time we spoke?`,
        },
        ...(deal
          ? [
              {
                icon: "trend" as const,
                label: "Where does the deal stand?",
                ask: `Where does ${deal} stand?`,
              },
            ]
          : []),
        {
          icon: "mail",
          label: `Draft a check-in to ${first}`,
          ask: `Draft a short check-in to ${first}.`,
        },
      ];
    }
    case "people list":
      return [
        { icon: "people", label: "Who's gone quiet?", ask: "Who in my Rolodex has gone quiet?" },
        { icon: "mail", label: "Who do I owe a reply?", ask: "Who am I waiting to reply to?" },
      ];
    case "calendar": {
      const next = valueOf(page, "Next");
      return next
        ? [
            {
              icon: "target",
              label: `Prepare for ${next}`,
              ask: `How should I prepare for ${next}?`,
            },
          ]
        : [];
    }
    case "meeting":
      return [
        {
          icon: "target",
          label: "What should I prepare?",
          ask: `What should I prepare for ${page.title}?`,
        },
      ];
    case "document":
      return [
        {
          icon: "flag",
          label: "What needs me first?",
          ask: `What in ${page.title} needs me first?`,
        },
        { icon: "clock", label: "What is due today?", ask: "What is due today?" },
      ];
    default:
      return [];
  }
}
