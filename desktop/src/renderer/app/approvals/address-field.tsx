// A draft card's address line (To, Cc, Bcc), suggesting people from the Rolodex as the user types.
import { type KeyboardEvent, useId, useState } from "react";
import { type RolodexPageEntry, useRolodexFind } from "../../api/rolodex-pages";
import { cn } from "../../lib/utils";
import { FIELD } from "./card-parts";
import { CHANGED } from "./in-place";

const MOST = 5;
const ASKED = 20;
const LETTERS = 2;

interface Suggested {
  name: string;
  address: string;
}

const typing = (line: string) => line.slice(line.lastIndexOf(",") + 1).trim();

const onLine = (line: string) =>
  new Set(
    line
      .split(",")
      .map((part) => (/<([^>]*)>/.exec(part)?.[1] ?? part).trim().toLowerCase())
      .filter(Boolean),
  );

const written = ({ name, address }: Suggested) =>
  name && name !== address && !/[,<>"]/.test(name) ? `${name} <${address}>` : address;

function suggestionsFor(pages: readonly RolodexPageEntry[], line: string): Suggested[] {
  const on = onLine(line);
  return pages
    .filter((page) => page.kind === "person" && !page.left_out)
    .flatMap((page) => page.emails.map((address) => ({ name: page.name, address })))
    .filter(({ address }) => !on.has(address.toLowerCase()))
    .slice(0, MOST);
}

export function AddressField({
  label,
  value,
  changed = false,
  placeholder,
  onChange,
}: {
  label: string;
  value: string;
  changed?: boolean;
  placeholder?: string;
  onChange: (value: string) => void;
}) {
  const id = useId();
  const note = useId();
  const list = useId();
  const [asking, setAsking] = useState(false);
  const [at, setAt] = useState(0);
  const words = asking ? typing(value) : "";
  const found = useRolodexFind(words.length >= LETTERS ? words : "", ASKED, { keep: true });
  const options = words.length >= LETTERS ? suggestionsFor(found.data?.pages ?? [], value) : [];
  const lit = Math.min(at, options.length - 1);
  const optionId = (index: number) => `${list}-${index}`;

  const pick = (person: Suggested) => {
    const before = value.slice(0, value.lastIndexOf(",") + 1);
    onChange(`${before}${before ? " " : ""}${written(person)}, `);
    setAsking(false);
  };
  const keyDown = (event: KeyboardEvent<HTMLInputElement>) => {
    const picked = options[lit];
    if (!picked) return;
    if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      event.preventDefault();
      const step = event.key === "ArrowDown" ? 1 : -1;
      setAt((lit + step + options.length) % options.length);
    } else if (
      event.key === "Enter" &&
      !event.metaKey &&
      !event.ctrlKey &&
      !event.repeat &&
      // Return that ends an input method's word is that word's, not a pick.
      !event.nativeEvent.isComposing
    ) {
      event.preventDefault();
      pick(picked);
    } else if (event.key === "Escape") {
      event.preventDefault();
      event.stopPropagation();
      setAsking(false);
    }
  };

  return (
    <div className="grid grid-cols-[4rem_1fr] items-center gap-2">
      <label htmlFor={id} className="text-meta text-ink-3">
        {label}
      </label>
      <div className="relative">
        <input
          id={id}
          role="combobox"
          aria-label={label}
          aria-describedby={changed ? note : undefined}
          aria-autocomplete="list"
          aria-expanded={options.length > 0}
          aria-controls={options.length > 0 ? list : undefined}
          aria-activedescendant={options.length > 0 ? optionId(lit) : undefined}
          autoComplete="off"
          className={cn(FIELD, "w-full", changed && "bg-paper-3")}
          value={value}
          placeholder={placeholder}
          onChange={(event) => {
            onChange(event.target.value);
            setAsking(true);
            setAt(0);
          }}
          onKeyDown={keyDown}
          onBlur={() => setAsking(false)}
        />
        {options.length > 0 && (
          <div
            id={list}
            role="listbox"
            aria-label="People"
            className="absolute top-full right-0 left-0 z-10 mt-1 flex flex-col gap-0.5 rounded-[10px] bg-paper-2 p-1 shadow-pop"
          >
            {options.map((person, index) => (
              <div
                key={person.address}
                id={optionId(index)}
                role="option"
                aria-selected={index === lit}
                // Picking keeps the field's focus, so typing goes on after the comma.
                onMouseDown={(event) => event.preventDefault()}
                onClick={() => pick(person)}
                className={cn(
                  "flex min-w-0 cursor-default items-baseline gap-2 rounded-inset px-2 py-1 text-row",
                  "[@media(hover:hover)]:hover:bg-paper",
                  index === lit && "bg-paper shadow-(--shadow-line)",
                )}
              >
                <span className="truncate text-ink">{person.name}</span>{" "}
                <span className="truncate text-meta text-ink-3">{person.address}</span>
              </div>
            ))}
          </div>
        )}
      </div>
      {changed && (
        <span id={note} className="sr-only">
          {CHANGED}
        </span>
      )}
    </div>
  );
}
