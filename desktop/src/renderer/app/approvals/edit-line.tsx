// A card's facts, changed where they stand: a line of words that is a field once touched, and the
// people it goes to, each taken off at their own face and added by name.
import {
  type KeyboardEvent,
  type MouseEvent,
  type ReactNode,
  useId,
  useRef,
  useState,
} from "react";
import { flushSync } from "react-dom";
import { usePeople } from "../../api/people";
import { useRolodexFind } from "../../api/rolodex-pages";
import { Face } from "../../components/face";
import { Icon } from "../../components/icon";
import { cn } from "../../lib/utils";
import { faceFor, NOBODY } from "./card-people";
import { CHANGED, InPlaceWords, useLeaveAfterPress } from "./in-place";
import { useMe } from "../calendar";
import { initials } from "../rolodex";
import { PRESS_ROOM } from "../../components/ui/press-room";

/** Words that show nothing of a field until the pointer or the keyboard is on them. */
const TOUCHED =
  "rounded-[6px] bg-transparent outline-none transition-[background-color,box-shadow] duration-150 ease-paper placeholder:text-ink-3 hover:bg-paper focus:bg-paper-2 focus:shadow-[inset_0_0_0_1.5px_var(--color-ink)]";

export function LineInput({
  label,
  value,
  placeholder,
  changed = false,
  className,
  onChange,
}: {
  label: string;
  value: string;
  placeholder?: string | undefined;
  /** The newest revision changed it. */
  changed?: boolean | undefined;
  className?: string | undefined;
  onChange: (value: string) => void;
}) {
  const note = useId();
  return (
    <>
      <input
        aria-label={label}
        aria-describedby={changed ? note : undefined}
        value={value}
        placeholder={placeholder}
        title={value}
        spellCheck={false}
        onChange={(event) => onChange(event.target.value)}
        className={cn(
          TOUCHED,
          "-mx-1.5 -my-0.5 field-sizing-content h-6 max-w-[calc(100%+12px)] min-w-16 truncate px-1.5",
          changed && "bg-paper-3",
          className,
        )}
      />
      {changed && <ChangedNote id={note} />}
    </>
  );
}

const ChangedNote = ({ id }: { id: string }) => (
  <span id={id} className="sr-only">
    {CHANGED}
  </span>
);

/** A title written where it stands: as many lines as it needs, and never a line break of its
 * own. */
export function TitleInput({
  label,
  value,
  changed = false,
  onChange,
}: {
  label: string;
  value: string;
  changed?: boolean | undefined;
  onChange: (value: string) => void;
}) {
  const note = useId();
  return (
    <>
      <textarea
        data-raw="editor"
        aria-label={label}
        aria-describedby={changed ? note : undefined}
        rows={1}
        value={value}
        placeholder={label}
        onChange={(event) => onChange(event.target.value.replace(/\s*\n\s*/g, " "))}
        onKeyDown={(event) => {
          if (event.key === "Enter" && !event.metaKey && !event.ctrlKey) event.preventDefault();
        }}
        className={cn(
          TOUCHED,
          "-mx-1.5 -my-0.5 block field-sizing-content w-[calc(100%+12px)] resize-none px-1.5 py-0.5 font-medium text-ink",
          changed && "bg-paper-3",
        )}
      />
      {changed && <ChangedNote id={note} />}
    </>
  );
}

/** Words of any length, drawn as `children` until pressed, then the whole of them to write in. */
export function WordsLine({
  label,
  words,
  changed = false,
  onChange,
  children,
}: {
  label: string;
  words: string;
  changed?: boolean | undefined;
  onChange: (words: string) => void;
  children: ReactNode;
}) {
  const [writing, setWriting] = useState(false);
  const leave = useLeaveAfterPress(() => setWriting(false));
  if (writing)
    return (
      <InPlaceWords
        label={label}
        rows={3}
        value={words}
        changed={changed}
        focused
        onChange={onChange}
        onBlur={leave}
      />
    );
  return (
    <button
      type="button"
      data-raw="field"
      title="Click to edit"
      onClick={() => setWriting(true)}
      className={cn(
        PRESS_ROOM,
        "-mx-1.5 block w-[calc(100%+12px)] cursor-text rounded-[6px] px-1.5 text-left transition-colors hover:bg-paper",
        changed && "bg-paper-3",
      )}
    >
      {words ? children : <span className="text-ink-3">None</span>}
    </button>
  );
}

const ADDRESS = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;
const isAddress = (words: string): boolean => ADDRESS.test(words.trim());

const FOUND = 4;

/** Everyone a card reaches in one line of it (To, Cc, Guests). `onTyping` hears whether words that
 * are nobody yet stand in the field, since a yes must not leave them behind. */
export function PeopleLine({
  label,
  people,
  added = "Add",
  start = false,
  onChange,
  onTyping,
}: {
  label: string;
  people: readonly string[];
  /** What the empty field says. */
  added?: string | undefined;
  /** Opened by a press, so the field takes the keyboard. */
  start?: boolean | undefined;
  onChange: (people: string[]) => void;
  onTyping?: ((typing: boolean) => void) | undefined;
}) {
  const [typed, setTyped] = useState("");
  const [at, setAt] = useState(0);
  const listId = useId();
  const known = usePeople(people).data?.people ?? NOBODY;
  const me = useMe();
  const words = typed.trim();
  const searched = useRolodexFind(isAddress(words) ? "" : words, FOUND * 2, { keep: true }).data;
  const found = words
    ? (searched?.pages ?? []).flatMap((page) => {
        const [address] = page.emails;
        return page.kind === "person" && address && !people.includes(address)
          ? [{ address, name: page.name }]
          : [];
      })
    : [];
  const offered = found.slice(0, FOUND);
  const type = (next: string) => {
    setTyped(next);
    setAt(0);
    onTyping?.(!!next.trim());
  };
  const add = (addresses: readonly string[]) => {
    const fresh = addresses.filter(
      (one, i) => !people.includes(one) && addresses.indexOf(one) === i,
    );
    if (fresh.length) onChange([...people, ...fresh]);
    type("");
  };
  const line = useRef<HTMLSpanElement>(null);
  /** Where the pointer took someone off: until it moves, the face that slides under it can't be
   * pressed off by the same hand. */
  const [stillAt, setStillAt] = useState<{ x: number; y: number } | null>(null);
  const takeOff = (address: string, event: MouseEvent<HTMLElement>) => {
    const pointed = event.detail > 0;
    if (pointed && stillAt) return;
    if (pointed) setStillAt({ x: event.clientX, y: event.clientY });
    const at = people.indexOf(address);
    // Drawn before the focus moves: to who stands there now, else to the field that adds.
    flushSync(() => onChange(people.filter((one) => one !== address)));
    const faces = line.current?.querySelectorAll<HTMLElement>("[data-raw=face]");
    (faces?.[at] ?? line.current?.querySelector<HTMLElement>("input"))?.focus();
  };
  /** Whether the words became someone: whole addresses, else the name the list stands on. */
  const settle = (): boolean => {
    const each = words.split(/[\s,;]+/).filter(Boolean);
    if (each.length && each.every(isAddress)) {
      add(each);
      return true;
    }
    const picked = offered[at];
    if (!picked) return false;
    add([picked.address]);
    return true;
  };
  const onKeyDown = (event: KeyboardEvent<HTMLInputElement>) => {
    if (event.key === "Backspace" && !typed && people.length) {
      event.preventDefault();
      onChange(people.slice(0, -1));
    } else if (event.key === "Escape" && typed) {
      event.preventDefault();
      event.stopPropagation();
      type("");
    } else if ((event.key === "ArrowDown" || event.key === "ArrowUp") && offered.length) {
      event.preventDefault();
      event.stopPropagation();
      setAt((at + (event.key === "ArrowDown" ? 1 : offered.length - 1)) % offered.length);
    } else if (
      words &&
      !event.metaKey &&
      !event.ctrlKey &&
      (event.key === "Enter" || event.key === "," || event.key === ";" || event.key === "Tab")
    ) {
      const settled = settle();
      if (settled || event.key !== "Tab") event.preventDefault();
    }
  };
  return (
    <span
      ref={line}
      data-still={stillAt ? "" : undefined}
      onPointerMove={(event) => {
        if (stillAt && Math.hypot(event.clientX - stillAt.x, event.clientY - stillAt.y) > 3)
          setStillAt(null);
      }}
      onPointerLeave={() => setStillAt(null)}
      className="group/line relative flex min-w-0 flex-wrap items-center gap-x-3 gap-y-1"
    >
      {people.map((address) => {
        const { name, letters } = faceFor(address, known, me);
        return (
          <span
            key={address}
            className="group/person inline-flex max-w-full min-w-0 items-center gap-1.5 text-ink-2"
          >
            <span className="truncate" title={name === address ? undefined : name}>
              {address}
            </span>
            <button
              type="button"
              data-raw="face"
              aria-label={`Take ${address} off ${label}`}
              title="Take off"
              onClick={(event) => takeOff(address, event)}
              className="relative order-first size-6 flex-none rounded-full"
            >
              <Face name={name} initials={letters} size="s" />
              <span className="absolute inset-0 grid place-items-center rounded-full bg-ink text-paper-2 opacity-0 transition-opacity duration-100 group-not-data-still/line:group-hover/person:opacity-100 group-has-focus-visible/person:opacity-100">
                <Icon name="x" size="xs" className="size-2.5" />
              </span>
            </button>
          </span>
        );
      })}
      <input
        role="combobox"
        aria-label={`Add to ${label}`}
        aria-expanded={offered.length > 0}
        aria-controls={listId}
        aria-activedescendant={offered.length ? `${listId}-${at}` : undefined}
        aria-autocomplete="list"
        autoFocus={start}
        value={typed}
        placeholder={added}
        spellCheck={false}
        autoComplete="off"
        onChange={(event) => type(event.target.value)}
        onKeyDown={onKeyDown}
        onBlur={() => {
          if (words && words.split(/[\s,;]+/).every(isAddress)) settle();
        }}
        className={cn(TOUCHED, "field-sizing-content h-6 max-w-full min-w-10 px-1.5")}
      />
      {offered.length > 0 && (
        <span
          role="listbox"
          id={listId}
          aria-label="People"
          className="absolute top-full left-0 z-20 mt-1 flex w-72 max-w-full flex-col rounded-inset bg-paper-2 p-1 shadow-(--shadow-pop)"
        >
          {offered.map(({ address, name }, index) => (
            <span
              key={address}
              role="option"
              id={`${listId}-${index}`}
              aria-selected={index === at}
              onPointerEnter={() => setAt(index)}
              onPointerDown={(event) => {
                event.preventDefault();
                add([address]);
              }}
              className={cn(
                "flex cursor-pointer items-center gap-2 rounded-[6px] px-2 py-1.5",
                index === at && "bg-paper",
              )}
            >
              <Face name={name} initials={initials(name)} size="s" />
              <span className="flex-none font-medium text-ink">{name}</span>
              <span className="min-w-0 truncate text-ink-3">{address}</span>
            </span>
          ))}
        </span>
      )}
    </span>
  );
}
