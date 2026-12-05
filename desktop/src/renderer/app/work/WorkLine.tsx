// An area's account (FIX-SPEC-R6 S5, R162, R182): R23's Atlas line, with no orb, with up to two
// sentences, then the money S23 places here: each book's dot, word and figure as Home's money line
// draws them, then the basis words Home uses, lower case. With a sentence of the area's own, R19's
// cue follows (`Hold ⌥ Space and ask “…”`): hidden while a card is lit, and moved whole to a line
// of its own when it does not fit beside the words (R48's wrap), never cut short. FIX-SPEC-AREAS
// A-R23: with anything drawn below the box, the line that says there is nothing here is not drawn;
// the money stands alone, or with no money the whole line is not drawn.
import { Fragment } from "react";
import { financialWords } from "../../api/financial";
import { useModelOff } from "../../api/health";
import { BOOK, BookMark } from "../../components/book-mark";
import { AtlasLine } from "../../components/page";
import { useNavigator } from "../../store/nav";
import { startSession, useChatStores } from "../session";
import type { AreaMoney } from "./area-money";
import type { Area } from "./areas";
import { NOTHING_HERE } from "./work-words";

/** The basis words Home's money uses (`moneyBasis`), lower case. */
const basisWords = (money: AreaMoney) => (money.realized ? "realized this month" : "in play");

export function WorkLine({
  area,
  sentences,
  money,
  quiet = false,
}: {
  area: Area;
  sentences: readonly string[];
  money: AreaMoney | null;
  /** The page shows something below (A-R23): `Atlas has nothing to show here yet.` is not said. */
  quiet?: boolean;
}) {
  const { chat } = useChatStores();
  const navigator = useNavigator();
  // The cue asks the model: with the model off it is neither drawn nor heard (R31).
  const modelOff = useModelOff();
  const ask = area.ask;
  const example =
    ask && !modelOff
      ? {
          words: ask,
          run: () =>
            void startSession(chat, navigator, ask, { from: { area: area.id, starter: null } }),
        }
      : undefined;
  const books = money
    ? (["grow", "save"] as const).filter((book) => money.figures.some((f) => f.book === book))
    : [];
  const said = quiet ? sentences.filter((one) => one !== NOTHING_HERE) : sentences;
  const hasMoney = !!money && books.length > 0;
  if (!said.length && !hasMoney) return null;
  return (
    <AtlasLine
      text={
        <div data-area-account="" className="flex flex-col gap-0.5">
          {said.length > 0 && (
            <p className="m-0">
              {said.map((sentence, i) => (
                <Fragment key={sentence}>
                  {i > 0 && " "}
                  {i === 0 && said.length > 1 ? (
                    <b className="font-medium">{sentence}</b>
                  ) : i === 0 ? (
                    sentence
                  ) : (
                    <span>{sentence}</span>
                  )}
                </Fragment>
              ))}
            </p>
          )}
          {money && hasMoney && (
            <p
              data-area-money=""
              className="m-0 flex flex-wrap items-center gap-x-3 text-meta tabular-nums"
            >
              {books.map((book) => (
                <span key={book} className="inline-flex items-center gap-1.5">
                  <BookMark book={book} /> <span>{BOOK[book].word}</span>{" "}
                  <b className="font-medium text-ink">{financialWords(money.figures, book)}</b>
                </span>
              ))}
              <span>{basisWords(money)}</span>
            </p>
          )}
        </div>
      }
      example={example}
    />
  );
}
