// What the month's work is worth, as the engine counts it: only cards that went out, each deal
// once.
import type { MonthFigure, WorthTallyResult } from "../../contract/generated";
import type { EngineClient } from "../../shared/engine-client";
import { defineEngineApi, useEngineApi } from "./engine-api";
import type { Tally, CardWorth, WorthApi } from "./worth";

export const engineTally = (engine: EngineClient): WorthApi => ({
  financial: async (area) => engine.request("financial.summary", area ? { area } : {}),
  tally: async () => tallyFrom(await engine.request("worth.tally", {})),
});

export const worthApi = defineEngineApi<WorthApi>("worth", engineTally);

export function useWorthApi(): WorthApi {
  return useEngineApi(worthApi);
}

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
export function monthWorths(figures: readonly MonthFigure[] | undefined): CardWorth[] {
  return (figures ?? []).map((f) => {
    const amount = f.amount_cents / 100;
    const usd = f.currency === "USD";
    return {
      usd: usd ? amount : 0,
      book: f.book,
      basis: f.basis,
      ...(f.how ? { note: { how: f.how } } : {}),
      ...(usd ? {} : { other: { amount, currency: f.currency } }),
    };
  });
}
