// An area's account: Atlas's line, with no orb, with up to two sentences, then the area's money:
// each book's dot, its figure and what it means. That there is nothing here yet is read out and
// never drawn: the page's own pieces show it, and with anything drawn below the box it isn't said
// at all. The money stands alone, or with no money the whole line is not drawn.
import { Fragment } from "react";
import { financialWords } from "../../api/financial";
import { BookMark } from "../../components/book-mark";
import { cn } from "../../lib/utils";
import type { AreaMoney } from "./area-money";
import type { Area } from "./areas";
import { AREA_GUIDE, moneyMeans, NOTHING_HERE } from "./work-words";

export function WorkLine({
  area,
  sentences,
  money,
  quiet = false,
  otherwise,
}: {
  area: Area;
  sentences: readonly string[];
  money: AreaMoney | null;
  quiet?: boolean;
  /** What the area is for, read out when it has nothing else to say. */
  otherwise?: string | undefined;
}) {
  const books = money
    ? (["grow", "save"] as const).filter((book) => money.figures.some((f) => f.book === book))
    : [];
  const said = quiet ? sentences.filter((one) => one !== NOTHING_HERE) : sentences;
  const guide = !quiet && said.includes(NOTHING_HERE) ? (AREA_GUIDE[area.id] ?? null) : null;
  const hasMoney = !!money && books.length > 0;
  if (!said.length && !hasMoney) return otherwise ? <p className="sr-only">{otherwise}</p> : null;
  return (
    <div data-area-account="" className="flex flex-col gap-0.5">
      {said.length > 0 && (
        <p className={cn("m-0", said.includes(NOTHING_HERE) && "sr-only")}>
          {said.map((sentence, i) => (
            <Fragment key={sentence}>
              {i > 0 && " "}
              {i === 0 && said.length > 1 ? (
                <b className="font-medium text-ink">{sentence}</b>
              ) : (
                sentence
              )}
            </Fragment>
          ))}
        </p>
      )}
      {guide && <p className="sr-only">{guide}</p>}
      {money && hasMoney && (
        <p data-area-money="" className="m-0 flex flex-wrap items-center gap-x-3">
          {books.map((book) => (
            <span key={book} className="inline-flex items-center gap-1.5">
              <BookMark book={book} />{" "}
              <b className="font-bold text-ink">{financialWords(money.figures, book)}</b>{" "}
              <span>{moneyMeans(book, money.realized)}</span>
            </span>
          ))}
        </p>
      )}
    </div>
  );
}
