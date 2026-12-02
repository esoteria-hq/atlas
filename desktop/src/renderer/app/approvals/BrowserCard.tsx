// A browser.send card's body: the page Atlas filled on the cloud computer, the button it would
// click, every text field's words exactly as they would go, and the picture it took of the page;
// and the fields' words as the rep rewords them.
import { useDraftFields } from "../../store/card-drafts";
import { useQuery } from "@tanstack/react-query";
import { createContext, type ReactNode, useContext } from "react";
import type { BrowserEdits, BrowserSend } from "../../../contract/generated";
import { Button } from "../../components/ui/button";
import { Textarea } from "../../components/ui/textarea";
import { Lines } from "./card-parts";
import { CardMainKey } from "../../components/card-frame";

/** A card's picture of its page (a JPEG, base64), or null when the engine has none. */
export type FetchPicture = (cardId: string) => Promise<string | null>;

/** How a browser card gets its picture; the view showing the transcript provides it. */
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

/** `cardId`'s picture, read once it is `wanted` and again each time the card shows, since a paid
 * purchase's confirmation can land after the first read; null until it comes, and for a card with
 * none. */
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
  // The page's fields as they would go; the heading already says what the page is (the user,
  // 2026-11-06: said once), and the picture shows it.
  return (
    <div className="flex flex-col gap-1">
      <Lines
        lines={[
          ...page.fields.map(({ label, value }): [string, ReactNode] => [
            label,
            <span className="whitespace-pre-wrap">{value}</span>,
          ]),
        ]}
      />
      {picture && (
        <img
          alt="The page Atlas filled"
          className="mt-1 max-h-64 rounded-inset object-contain object-top shadow-[inset_0_0_0_1px_var(--color-hair)]"
          src={`data:image/jpeg;base64,${picture}`}
        />
      )}
    </div>
  );
}

/** Each text field's words as the rep edits them; Approve sends only the ones they changed. */
export function BrowserEditor({
  page,
  disabled,
  yes,
  onYes,
  onCancel,
}: {
  page: BrowserSend;
  disabled: boolean;
  yes: string;
  onYes: (edits: BrowserEdits) => void;
  onCancel: () => void;
}) {
  const [draft, setDraft] = useDraftFields(
    Object.fromEntries(page.fields.map(({ label, value }) => [label, value])),
  );
  const changed = (): BrowserEdits => ({
    fields: Object.fromEntries(
      page.fields
        .filter(({ label, value }) => draft[label] !== value)
        .map(({ label }) => [label, draft[label] ?? ""]),
    ),
  });
  return (
    <div className="flex flex-col gap-2">
      {page.fields.map(({ label, one_line }) => (
        <label key={label} className="flex flex-col gap-1">
          <span className="text-meta text-ink-3">{label}</span>
          {one_line ? (
            // A field that holds one line takes no line break: one typed there would be an Enter,
            // which can send the page before Atlas checks it.
            <input
              aria-label={label}
              className="h-8 rounded-[10px] bg-paper-2 px-2.5 text-body shadow-[inset_0_0_0_1px_var(--color-hair)] outline-none focus:shadow-[inset_0_0_0_1.5px_var(--color-ink)]"
              value={draft[label] ?? ""}
              onChange={(event) => setDraft({ ...draft, [label]: event.target.value })}
              onKeyDown={(event) => event.key === "Enter" && event.preventDefault()}
            />
          ) : (
            <Textarea
              aria-label={label}
              rows={Math.min(8, Math.max(1, (draft[label] ?? "").split("\n").length))}
              value={draft[label] ?? ""}
              onChange={(event) => setDraft({ ...draft, [label]: event.target.value })}
            />
          )}
        </label>
      ))}
      <div className="flex justify-end gap-2">
        <Button size="sm" variant="ghost" onClick={onCancel}>
          Cancel
        </Button>
        <CardMainKey disabled={disabled} onClick={() => onYes(changed())}>
          {yes}
        </CardMainKey>
      </div>
    </div>
  );
}
