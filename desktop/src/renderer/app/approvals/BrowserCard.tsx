// A browser.send card's body: the page Atlas filled on the cloud computer and the fields it sends.
import { useQuery } from "@tanstack/react-query";
import { createContext, type ReactNode, useContext } from "react";
import type { BrowserSend } from "../../../contract/generated";
import { Lines } from "./card-parts";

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

export function BrowserShown({ cardId, page }: { cardId: string; page: BrowserSend }) {
  const picture = useCardPicture(cardId);
  return (
    <div className="flex flex-col gap-2.5">
      <Lines
        divided={!!picture}
        lines={page.fields.map(({ label, value }): [string, ReactNode] => [
          label,
          <span key={label} className="whitespace-pre-wrap">
            {value}
          </span>,
        ])}
      />
      {picture && (
        <img
          alt="The page Atlas filled"
          className="max-h-64 rounded-inset object-contain object-top shadow-[inset_0_0_0_1px_var(--color-hair)]"
          src={`data:image/jpeg;base64,${picture}`}
        />
      )}
    </div>
  );
}
