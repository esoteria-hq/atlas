// Find a time's Who field: the guests picked so far, and the field that adds one.
import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import type { Person } from "../../api/people";
import {
  type RolodexPageEntry,
  rolodexFindQuery,
  useRolodexApi,
  useRolodexFind,
} from "../../api/rolodex-pages";
import { Face } from "../../components/face";
import { Icon } from "../../components/icon";
import { Button } from "../../components/ui/button";
import { attempt } from "../../lib/attempt";
import { initials } from "../rolodex";

const SUGGESTED = 5;
const SEARCHED = SUGGESTED * 2;

export interface Guest {
  email: string;
  name: string | null;
}

const isAddress = (words: string) => /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(words.trim());

const typedMatches = (p: Guest, typed: string) => {
  const name = (p.name ?? "").toLowerCase();
  return (
    name.startsWith(typed) ||
    name.split(/\s+/).some((word) => word.startsWith(typed)) ||
    p.email.toLowerCase().startsWith(typed)
  );
};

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
  people: readonly Person[];
  guests: readonly string[];
  nameOf: (guest: string) => string | null;
  onAdd: (guest: Guest) => void;
  onRemove: (guest: string) => void;
}) {
  const rolodexApi = useRolodexApi();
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
  const enter = async (words: string) => {
    let found: readonly Guest[] = isAddress(words) ? [] : matched;
    if (!found.length && !isAddress(words)) {
      const read = await attempt(queries.fetchQuery(rolodexFindQuery(rolodexApi, asked, SEARCHED)));
      found = read.ok ? [...local, ...guestsOf(read.value.pages)] : local;
    }
    const best = newcomers(found)[0];
    if (best) onAdd(best);
    else if (!found.some((p) => guests.includes(p.email))) onAdd({ email: words, name: null });
    setTyped((now) => (now === words ? "" : now));
  };

  return (
    <div className="flex flex-col gap-2">
      <div className="flex min-h-11 flex-wrap items-center gap-1.5 rounded-paper bg-paper-2 px-3 py-1.5 shadow-[inset_0_0_0_1px_var(--color-hair)] focus-within:shadow-[inset_0_0_0_1.5px_var(--color-ink)]">
        {guests.map((g) => (
          <span
            key={g}
            className="inline-flex h-7 items-center gap-1 rounded-[6px] bg-paper-3 pr-1 pl-0.5 text-meta text-ink"
          >
            <Face name={nameOf(g) ?? g} initials={initials(nameOf(g) ?? g)} size="s" />
            <span className="pl-1">{nameOf(g) ?? g}</span>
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
          placeholder={guests.length ? "Add someone" : "Who? A name from People or an email"}
          onChange={(e) => setTyped(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" || e.key === "," || e.key === "Tab") {
              if (!typed.trim()) return;
              e.preventDefault();
              void enter(typed);
            }
          }}
          className="h-8 min-w-[220px] flex-1 bg-transparent text-row leading-[1.55] text-ink outline-none placeholder:text-ink-3"
        />
      </div>
      {suggestions.length > 0 && (asked || guests.length < 4) && (
        <div className="flex flex-wrap items-center gap-1.5 text-faint text-ink-3">
          {suggestions.map((p) => (
            <button
              data-raw="chip"
              key={p.email}
              type="button"
              onClick={() => pick(p)}
              className="leaf inline-flex h-9 items-center gap-2 rounded-[10px] pr-3.5 pl-1.5 text-meta font-medium text-ink-2 hover:text-ink"
            >
              <Face name={p.name ?? p.email} initials={initials(p.name ?? p.email)} size="s" />
              {p.name ?? p.email}
            </button>
          ))}
        </div>
      )}
    </div>
  );
}
