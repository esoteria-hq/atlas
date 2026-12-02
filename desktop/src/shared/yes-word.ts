// A card's yes under way ("Booking"), gone through ("Booked") or not ("Didn't book"), from the
// yes word the engine names on the card ("Book"), with the engine's own tables of the words that
// break the rule (`YES_FORMS`, atlas.api.yes_forms). A card's outcome carries its yes in each form
// (`ApprovalCard.outcome.yes`); these say it for a card an older engine sent without one, and for
// a Result on Home, which is a Trail record, not a card.
import { YES_FORMS } from "../contract/generated";

const UNDER_WAY: Readonly<Record<string, string>> = YES_FORMS.underWay;
const WENT: Readonly<Record<string, string>> = YES_FORMS.went;

/** The yes under way: its first word's -ing form, the rest as it is ("Cancelling meeting",
 * "Saying maybe", "Spending credits"); a yes of two verbs only the first ("Pay and start":
 * "Paying"). */
export function underWay(yes: string): string {
  const [first = "", ...after] = yes.split(" ");
  const rest = after[0] === "and" ? [] : after;
  const word = first.toLowerCase();
  const doing =
    UNDER_WAY[word] ??
    (/[^aeiouy]e$/.test(word) || /[^e]ue$/.test(word) ? `${word.slice(0, -1)}ing` : `${word}ing`);
  return [doing.charAt(0).toUpperCase() + doing.slice(1), ...rest].join(" ");
}

/** The yes's first word and the rest, the rest dropped after a yes of two verbs ("Pay and
 * start"). */
function verbOf(yes: string): { word: string; rest: string[] } {
  const [first = "", ...after] = yes.split(" ");
  return { word: first.toLowerCase(), rest: after[0] === "and" ? [] : after };
}

const capital = (words: string) => words.charAt(0).toUpperCase() + words.slice(1);

/** The yes gone through: its first word's past form, the rest as it is ("Booked", "Spent
 * credits", "Added to note"). */
export function wentThrough(yes: string): string {
  const { word, rest } = verbOf(yes);
  const went =
    WENT[word] ??
    (word.endsWith("e")
      ? `${word}d`
      : /[^aeiou]y$/.test(word)
        ? `${word.slice(0, -1)}ied`
        : `${word}ed`);
  return capital([went, ...rest].join(" "));
}

/** The yes that didn't go through: "Didn't book", "Didn't spend credits". */
export function notThrough(yes: string): string {
  const { word, rest } = verbOf(yes);
  return ["Didn't", word, ...rest].join(" ");
}

/** A card's summary beside the pill saying its yes went, without the yes's words the pill already
 * says ("Declined · Contoso review"; "Added rule · Ask first: …"), as the engine words it
 * (atlas.api.outcome_views). */
export function afterItsYes(summary: string, yes: string): string {
  const words = summary.split(" ");
  let said = 0;
  for (const each of yes.split(" ")) {
    if (said < words.length - 1 && words[said]?.toLowerCase() === each.toLowerCase()) said += 1;
    else break;
  }
  if (said && words[said] === "to" && said < words.length - 1) said += 1;
  return words.slice(said).join(" ");
}
