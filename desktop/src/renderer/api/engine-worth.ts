// What the month's work is worth, as the engine counts it (`worth.tally`, a routine's `worth`):
// only cards that went out, each deal once at its latest amount, each currency on its own.
import type { MonthFigure, WorthTallyResult } from "../../contract/generated";
import type { EngineClient } from "../../shared/engine-client";
import type { Reads } from "./source-map";
import type { Tally, Worth } from "./worth";

/** Home's month line and What Atlas did's doors, read from the engine. */
export const engineTally = (engine: EngineClient): Reads<"tally"> => ({
  financial: async (area) => engine.request("financial.summary", area ? { area } : {}),
  tally: async () => tallyFrom(await engine.request("worth.tally", {})),
});

/** The engine's tally as the app shows it: dollars in Grow and Save, other currencies apart. */
export function tallyFrom({ figures, answers }: WorthTallyResult): Tally {
  const dollars = (book: "grow" | "save") =>
    figures.find((f) => f.currency === "USD" && f.book === book)?.amount_cents ?? 0;
  return {
    grow: dollars("grow") / 100,
    save: dollars("save") / 100,
    answers,
    other: figures
      .filter((f) => f.currency !== "USD")
      .map((f) => ({ book: f.book, amount: f.amount_cents / 100, currency: f.currency })),
  };
}

/** What a routine's cards that went out this month are worth: one figure per book and currency,
 * with the deals it rests on and how it adds up, as a card's worth reads. */
export function monthWorths(figures: readonly MonthFigure[] | undefined): Worth[] {
  return (figures ?? []).map((f) => {
    const amount = f.amount_cents / 100;
    const usd = f.currency === "USD";
    return {
      usd: usd ? amount : 0,
      book: f.book,
      basis: f.basis,
      how: f.how,
      ...(usd ? {} : { other: { amount, currency: f.currency } }),
    };
  });
}
