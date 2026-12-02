// The fake engine's asks about a person's page or a document (page.ask, page.history): each
// answered at once with `reply`, kept per page in a session of its own as the engine keeps it; and
// what Atlas suggests asking on any page (page.suggest): `suggest`'s answer for the page, none
// unless a test gives some, each page asked noted in `suggested`; and what the user was shown and
// picked of them (suggestion.shown, suggestion.picked), each report kept in `shown` and `picked`,
// or refused while `reportsFail`.
import type {
  AnsweredAsk,
  AskedPage,
  PageSuggestion,
  SuggestedPage,
  SuggestionPickedParams,
  SuggestionShownParams,
} from "../../src/contract/generated";
import type { FakeEngine } from "./fake-engine";

export class FakePageAsks {
  /** What was asked on each page, by "kind:id". */
  history = new Map<string, AnsweredAsk[]>();
  reply = "Dana asked for the renewal terms in writing.";
  /** What Atlas suggests asking on a page; none unless a test says. */
  suggest: (page: SuggestedPage) => PageSuggestion[] = () => [];
  /** Every page Atlas was asked to suggest for, in order. */
  suggested: SuggestedPage[] = [];
  /** Every report of suggestions shown and picked, in order, their request keys left out. */
  shown: Omit<SuggestionShownParams, "request_key">[] = [];
  picked: Omit<SuggestionPickedParams, "request_key">[] = [];
  /** The engine refuses every report. */
  reportsFail = false;
  readonly handlers: Pick<
    FakeEngine["handlers"],
    "page.ask" | "page.history" | "page.suggest" | "suggestion.shown" | "suggestion.picked"
  > = {
    "suggestion.shown": ({ place, labels }, { answer, refuse }) => {
      if (this.reportsFail) return refuse({ code: -32603, message: "Atlas hit a problem." });
      this.shown.push({ place, labels });
      answer({});
    },
    "suggestion.picked": ({ place, label, ask, how }, { answer, refuse }) => {
      if (this.reportsFail) return refuse({ code: -32603, message: "Atlas hit a problem." });
      this.picked.push({ place, label, ask, how });
      answer({});
    },
    "page.suggest": ({ page }, { answer }) => {
      this.suggested.push(page);
      answer({ asks: this.suggest(page) });
    },
    "page.ask": ({ page, text }, { answer }) => {
      const asks = this.history.get(keyOf(page)) ?? [];
      asks.push({ question: text, answer: this.reply });
      this.history.set(keyOf(page), asks);
      answer({ text: this.reply, status: "complete", session_id: this.sessionOf(page) });
    },
    "page.history": ({ page }, { answer }) => answer({ asks: this.history.get(keyOf(page)) ?? [] }),
  };

  /** The session a page's asks are kept in, where whatever Atlas proposes there waits. */
  sessionOf(page: AskedPage): string {
    return `page-session-${keyOf(page)}`;
  }
}

const keyOf = (page: AskedPage) => `${page.kind}:${page.id}`;
