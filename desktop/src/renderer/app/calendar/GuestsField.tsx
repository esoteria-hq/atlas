// Find a time's Who field (ESO-175): the guests picked so far, and the field that adds one. Typed
// words search the Rolodex (rolodex.pages, as ⌘K does); until it answers, the chips are the
// calendar's people whose name, a word of it or address the words start. A chip adds that person
// by their address; Enter, Tab or a comma adds the best match, waiting for the Rolodex when nothing
// matched yet, else the words as typed. A whole address goes as typed; part of one finds its person.
import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import type { Person } from "../../api/people";
import { type RolodexPageEntry, rolodexFindQuery, useRolodexFind } from "../../api/rolodex-pages";
import { useSources } from "../../api/sources";
import { Icon } from "../../components/icon";
import { Button } from "../../components/ui/button";
import { attempt } from "../../lib/attempt";

/** People the field suggests at once. */
const SUGGESTED = 5;
/** The Rolodex's matches asked for: more than shown, as some are guests already. */
const SEARCHED = SUGGESTED * 2;

/** Someone the field adds: their address, and their name when Atlas knows it. */
export interface Guest {
  email: string;
  name: string | null;
}

/** A whole address (someone@somewhere.tld): it goes as typed, never as a match for part of one. */
const isAddress = (words: string) => /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(words.trim());

/** Whether `typed` (lower case) starts their name, a word of it, or their address. */
const typedMatches = (p: Guest, typed: string) => {
  const name = (p.name ?? "").toLowerCase();
  return (
    name.startsWith(typed) ||
    name.split(/\s+/).some((word) => word.startsWith(typed)) ||
    p.email.toLowerCase().startsWith(typed)
  );
};

/** The people among a Find's pages, by their first address; someone with none can't be invited. */
const guestsOf = (pages: readonly RolodexPageEntry[]): Guest[] =>
  pages
    .filter((page) => page.kind === "person" && page.emails[0])
    .map((page) => ({ email: page.emails[0] ?? "", name: page.name }));

export function GuestsField({
  people,
  guests,
  nameOf,
  onAdd,
  onRemove,
}: {
  /** The calendar's people: the chips while nothing is typed. */
  people: readonly Person[];
  guests: readonly string[];
  /** A guest's full name, when Atlas knows it. */
  nameOf: (guest: string) => string | null;
  onAdd: (guest: Guest) => void;
  onRemove: (guest: string) => void;
}) {
  const sources = useSources();
  const queries = useQueryClient();
  const [typed, setTyped] = useState("");
  const asked = typed.trim().toLowerCase();
  const searched = useRolodexFind(asked, SEARCHED).data?.pages ?? [];
  const newcomers = (found: readonly Guest[]) =>
    found.filter(
      (p, i) =>
        p.email && !guests.includes(p.email) && found.findIndex((q) => q.email === p.email) === i,
    );
  const local = asked ? people.filter((p) => typedMatches(p, asked)) : [];
  const matched = [...local, ...guestsOf(searched)];
  const suggestions = newcomers(asked ? matched : people).slice(0, SUGGESTED);

  const pick = (guest: Guest) => {
    onAdd(guest);
    setTyped("");
  };
  // The words pressed on: their best match not yet a guest; nothing when they name only guests;
  // else the words as typed. The field clears only if nothing new was typed while it waited.
  const enter = async (words: string) => {
    let found: readonly Guest[] = isAddress(words) ? [] : matched;
    if (!found.length && !isAddress(words)) {
      const read = await attempt(queries.fetchQuery(rolodexFindQuery(sources, asked, SEARCHED)));
      found = read.ok ? [...local, ...guestsOf(read.value.pages)] : local;
    }
    const best = newcomers(found)[0];
    if (best) onAdd(best);
    else if (!found.some((p) => guests.includes(p.email))) onAdd({ email: words, name: null });
    setTyped((now) => (now === words ? "" : now));
  };

  return (
    <div className="flex flex-col gap-2">
      <div className="flex flex-wrap items-center gap-1.5">
        {guests.map((g) => (
          <span
            key={g}
            className="inline-flex h-7 items-center gap-1 rounded-full bg-paper pr-1 pl-2.5 text-meta text-ink shadow-[inset_0_0_0_1px_var(--color-hair-2)]"
          >
            {nameOf(g) ?? g}
            <Button
              type="button"
              variant="faint"
              size="icon-xs"
              aria-label={`Remove ${nameOf(g) ?? g}`}
              onClick={() => onRemove(g)}
            >
              <Icon name="x" size="xs" />
            </Button>
          </span>
        ))}
        <input
          aria-label="Guests"
          value={typed}
          placeholder={guests.length ? "Add someone" : "Who? A name from your Rolodex or an email"}
          onChange={(e) => setTyped(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" || e.key === "," || e.key === "Tab") {
              if (!typed.trim()) return;
              e.preventDefault();
              void enter(typed);
            }
          }}
          className="h-8 min-w-[220px] flex-1 bg-transparent text-row leading-[1.55] text-ink outline-none placeholder:text-ink-3 focus:shadow-[inset_0_-1.5px_0_var(--color-ink)]"
        />
      </div>
      {/* Past three guests, the calendar's people stop showing; what typed words find still shows. */}
      {suggestions.length > 0 && (asked || guests.length < 4) && (
        <div className="flex flex-wrap items-center gap-1.5 text-faint text-ink-3">
          {suggestions.map((p) => (
            <button
              data-raw="chip"
              key={p.email}
              type="button"
              onClick={() => pick(p)}
              className="inline-flex h-6 items-center gap-1 rounded-full px-2 text-ink-2 shadow-[inset_0_0_0_1px_var(--color-hair-2)] hover:text-ink"
            >
              <Icon name="plus" size="xs" />
              {p.name ?? p.email}
            </button>
          ))}
        </div>
      )}
    </div>
  );
}
