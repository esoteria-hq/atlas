// A browser.send card's body: the page Atlas filled on the cloud computer and the fields it sends.
import { useQuery } from "@tanstack/react-query";
import { createContext, type ReactNode, useContext } from "react";
import type { BrowserSend } from "../../../contract/generated";
import type { CardEdits } from "../../store/chat";
import { useDraftFields } from "../../store/card-drafts";
import { Lines } from "./card-parts";
import { LineInput, WordsLine } from "./edit-line";
import { type InPlaceProps, sendsOnModEnter, useReport } from "./in-place";

/** A card's picture of its page (a JPEG, base64), or null when the engine has none. */
export type FetchPicture = (cardId: string) => Promise<string | null>;

export const PictureContext = createContext<FetchPicture>(async () => null);

// Each view's fetch, numbered for the query key, which can't hold a function.
const fetchers = new WeakMap<FetchPicture, number>();
let fetchersSeen = 0;

function fetcherNumber(fetchPicture: FetchPicture): number {
  let number = fetchers.get(fetchPicture);
  if (number === undefined) {
    number = ++fetchersSeen;
    fetchers.set(fetchPicture, number);
  }
  return number;
}

/** Read again each time the card shows, since a purchase's confirmation can land later; null until
 * it comes, and for a card with none. */
export function useCardPicture(cardId: string, wanted = true): string | null {
  const fetchPicture = useContext(PictureContext);
  const read = useQuery({
    queryKey: ["card-picture", fetcherNumber(fetchPicture), cardId],
    queryFn: () => fetchPicture(cardId),
    enabled: wanted,
  });
  return read.data ?? null;
}

function PageAsFilled({ cardId }: { cardId: string }) {
  const picture = useCardPicture(cardId);
  if (!picture) return null;
  return (
    <img
      alt="The page Atlas filled"
      className="max-h-64 rounded-inset object-contain object-top shadow-[inset_0_0_0_1px_var(--color-hair)]"
      src={`data:image/jpeg;base64,${picture}`}
    />
  );
}

export function BrowserShown({ cardId, page }: { cardId: string; page: BrowserSend }) {
  return (
    <div className="flex flex-col gap-2.5">
      <Lines
        divided
        lines={page.fields.map(({ label, value }): [string, ReactNode] => [
          label,
          <span key={label} className="whitespace-pre-wrap">
            {value}
          </span>,
        ])}
      />
      <PageAsFilled cardId={cardId} />
    </div>
  );
}

/** Its text fields changed where they stand; its yes sends only the words the user changed. */
export function BrowserInPlace({
  cardId,
  page,
  report,
  onSend,
}: InPlaceProps & { cardId: string; page: BrowserSend }) {
  const filled = Object.fromEntries(page.fields.map(({ label, value }) => [label, value]));
  const [draft, setDraft] = useDraftFields<Record<string, string>>(filled);
  const changed = Object.entries(draft).filter(([label, value]) => value !== filled[label]);
  const edits: CardEdits = changed.length ? { fields: Object.fromEntries(changed) } : {};
  useReport({ edits, ready: true }, report);
  return (
    <div className="flex flex-col gap-2.5" onKeyDown={sendsOnModEnter(onSend)}>
      <Lines
        divided
        lines={page.fields.map(({ label, value, one_line: oneLine }): [string, ReactNode] => {
          const words = draft[label] ?? value;
          const onChange = (next: string) => setDraft((now) => ({ ...now, [label]: next }));
          return [
            label,
            oneLine ? (
              <LineInput key={label} label={label} value={words} onChange={onChange} />
            ) : (
              <WordsLine key={label} label={label} words={words} onChange={onChange}>
                <span className="whitespace-pre-wrap">{words}</span>
              </WordsLine>
            ),
          ];
        })}
      />
      <PageAsFilled cardId={cardId} />
    </div>
  );
}
