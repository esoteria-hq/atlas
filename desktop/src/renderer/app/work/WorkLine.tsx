// An area's account: Atlas's line, with no orb, with up to two sentences, then the area's money:
// each book's dot, word and figure as Home's money line draws them, then the basis words Home uses,
// lower case. With a sentence of the area's own, the cue follows (`Hold ⌥ Space and ask “…”`):
// hidden while a card is lit, and moved whole to a line of its own when it does not fit beside the
// words, never cut short. With anything drawn below the box, the line that says there is nothing
// here is not drawn; the money stands alone, or with no money the whole line is not drawn.
import { Fragment } from "react";
import { financialWords } from "../../api/financial";
import { useModelOff } from "../../api/health";
import { BOOK, BookMark } from "../../components/book-mark";
import { AtlasLine } from "../../components/page";
import { useNavigator } from "../../store/nav";
import { startSession, useChatStores } from "../session";
import type { AreaMoney } from "./area-money";
import type { Area } from "./areas";
import { AREA_GUIDE, NOTHING_HERE } from "./work-words";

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
  quiet?: boolean;
}) {
  const { chat } = useChatStores();
  const navigator = useNavigator();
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
  const guide = !quiet && said.includes(NOTHING_HERE) ? (AREA_GUIDE[area.id] ?? null) : null;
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
          {guide && <p className="m-0 text-meta text-ink-3">{guide}</p>}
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
