// A question's answers side by side in one tray, with one lit sheet under them. The sheet glides to
// the answer under the pointer or the arrow keys, goes down to the user's own words when they are
// typed, and opens across the tray once an answer is given, the others folding to their letters so
// another is still one press away. A press may slide: the answer it is let go over is the one
// picked, and with several to pick it picks each it crosses.
import {
  type CSSProperties,
  type KeyboardEvent,
  type PointerEvent,
  type ReactNode,
  useId,
  useRef,
  useState,
} from "react";
import type { AskedQuestion } from "../../../contract/generated";
import { Icon, type IconName } from "../../components/icon";
import { after } from "../../lib/timers";
import { useArrivesFrom } from "../../lib/use-arrives-from";
import { useSheetUnder } from "../../lib/use-sheet-under";
import { useWidth } from "../../lib/use-width";
import { cn } from "../../lib/utils";
import { answerRows } from "./answer-rows";
import "./answer-tray.css";
import { keyOf, letterOf, SKIPPED } from "./question-steps";

/** The user's own words, as the sheet's place beside the answers. */
const OWN = "own";

/** An answer on its way, with Undo until it goes. */
export interface Going {
  /** The words given. */
  readonly words: string;
  readonly at: number;
  readonly wait: number;
}

export function AnswerTray({
  question,
  answer,
  picks = [],
  going = null,
  disabled,
  readOnly = false,
  step = 0,
  drafting = false,
  keyless = false,
  own,
  files,
  onPick,
}: {
  question: AskedQuestion;
  answer?: string | undefined;
  picks?: readonly string[] | undefined;
  going?: Going | null | undefined;
  disabled: boolean;
  readOnly?: boolean | undefined;
  /** Which of several questions this is: its answers come in from the side it is gone to. */
  step?: number | undefined;
  /** The user has words of their own typed. */
  drafting?: boolean | undefined;
  /** Its letters aren't listened for until the card is entered, so they aren't drawn. */
  keyless?: boolean | undefined;
  /** The line their own words are typed on. */
  own?: ReactNode;
  files?: ReactNode;
  onPick: (option: string) => void;
}) {
  const { options, multi_select: many = false } = question;
  const tray = useRef<HTMLDivElement>(null);
  const width = useWidth(tray);
  const ids = useId();
  const [touched, setTouched] = useState<string | null>(null);
  const [inOwn, setInOwn] = useState(false);
  const details = question.option_details;
  const rows = answerRows(
    options.map((words) => ({ words, detail: details?.[words]?.description ?? undefined })),
    width,
  );
  const detailed = options.filter((words) => details?.[words]?.description).length;
  const mixed = detailed > 0 && detailed < options.length;
  const stacked = options.length > 1 && rows.length === options.length;
  const given = many ? (going?.words.split("\n") ?? picks) : [going?.words ?? answer ?? ""];
  const chosen = options.findIndex((option) => given.includes(option));
  const primary = options.findIndex((option) => details?.[option]?.style === "primary");
  const ownWords = going !== null && !options.some((option) => given.includes(option));
  const rests = chosen >= 0 ? chosen : readOnly ? -1 : primary;
  const typing = inOwn || drafting;
  // The picked ones have a sheet each, so the gliding one is only the hand's.
  const at = ownWords
    ? OWN
    : many
      ? going || readOnly
        ? null
        : (touched ?? (typing ? OWN : null))
      : going
        ? String(chosen)
        : ((disabled ? null : touched) ?? (typing ? OWN : restsAt(rests)));
  const folds = going !== null && !many && !ownWords;
  const sheet = useSheetUnder(tray, { at, rows, fold: folds });
  useArrivesFrom(tray, step);
  const slide = useSlide({ options, picks, many, disabled, onPick, onOver: setTouched });
  const firstOf = rows.map((_, row) => rows.slice(0, row).reduce((sum, count) => sum + count, 0));
  const chosenRow = firstOf.filter((first) => first <= chosen).length - 1;

  return (
    <div
      ref={tray}
      data-answers=""
      data-stacked={stacked ? "" : undefined}
      data-going={going ? "" : undefined}
      data-many={many ? "" : undefined}
      data-still={readOnly ? "" : undefined}
      data-keyless={keyless && !going ? "" : undefined}
      data-mixed={mixed ? "" : undefined}
      className="answers"
      onKeyDown={(event) => arrows(event, tray.current, rows)}
    >
      <span ref={sheet} aria-hidden="true" data-sheet="" className="answers-sheet">
        {going && !many && <Drain key={going.at} going={going} />}
      </span>
      {options.length > 0 && (
        <div role="group" aria-label={question.question} className="answers-group" {...slide.on}>
          {rows.map((across, row) => (
            <div
              key={row}
              data-answer-row=""
              data-folds={folds && row === chosenRow && across > 1 ? "" : undefined}
              className="answers-row"
              style={vars({ "--across": across })}
            >
              {options.slice(firstOf[row], (firstOf[row] ?? 0) + across).map((option, place) => {
                const index = (firstOf[row] ?? 0) + place;
                const detail = details?.[option];
                const picked = given.includes(option);
                return (
                  <Answer
                    key={index}
                    cell={index}
                    letter={keyOf(options, index)}
                    keys={
                      keyOf(options, index) === letterOf(index)
                        ? letterOf(index)
                        : `${keyOf(options, index)} ${letterOf(index)}`
                    }
                    words={option}
                    detail={detail?.description ?? undefined}
                    detailId={`${ids}-${index}`}
                    picked={picked}
                    many={many}
                    suggested={index === primary}
                    danger={detail?.style === "danger" || option === question.danger}
                    recedes={(going !== null || readOnly) && !picked}
                    disabled={disabled}
                    onFocus={() => setTouched(String(index))}
                    onBlur={() => setTouched(null)}
                    onClick={() => slide.click(option)}
                  />
                );
              })}
            </div>
          ))}
        </div>
      )}
      {files}
      {own && (
        <div
          data-answer={OWN}
          data-answer-row=""
          data-recedes={going && !ownWords ? "" : undefined}
          data-alone={options.length === 0 ? "" : undefined}
          className="answers-own"
          onFocus={() => setInOwn(true)}
          onBlur={() => setInOwn(false)}
        >
          {own}
        </div>
      )}
      {answer === SKIPPED && !going && (
        <p className="m-0 px-3 py-1 text-faint text-ink-3">
          {readOnly ? "Skipped." : "Skipped. Pick one to answer it after all."}
        </p>
      )}
    </div>
  );
}

const restsAt = (index: number) => (index < 0 ? null : String(index));

const vars = (set: CSSProperties & Record<`--${string}`, string | number>): CSSProperties => set;

function Answer({
  cell,
  letter,
  keys,
  words,
  detail,
  detailId,
  picked,
  many,
  suggested,
  danger,
  recedes,
  disabled,
  onFocus,
  onBlur,
  onClick,
}: {
  cell: number;
  letter: string;
  keys: string;
  words: string;
  detail: string | undefined;
  detailId: string;
  picked: boolean;
  many: boolean;
  suggested: boolean;
  danger: boolean;
  recedes: boolean;
  disabled: boolean;
  onFocus: () => void;
  onBlur: () => void;
  onClick: () => void;
}) {
  return (
    <button
      data-raw="tile"
      type="button"
      data-answer={cell}
      data-picked={picked ? "" : undefined}
      data-recedes={recedes ? "" : undefined}
      disabled={disabled}
      aria-label={words}
      aria-pressed={picked}
      aria-keyshortcuts={keys}
      aria-describedby={detail ? detailId : undefined}
      onFocus={onFocus}
      onBlur={onBlur}
      onClick={onClick}
      className="answer"
    >
      <span className="answer-in">
        <AnswerKeycap picked={picked} many={many}>
          {letter}
        </AnswerKeycap>
        {suggested && <span className="answer-tip">Suggested</span>}
        <span className="answer-said">
          <span className={cn("answer-words font-medium", danger && "text-warn")}>{words}</span>
          {detail && (
            <span id={detailId} className="text-meta leading-[18px] text-ink-3">
              {detail}
            </span>
          )}
        </span>
      </span>
    </button>
  );
}

export function AnswerKeycap({
  picked = false,
  many = false,
  icon,
  children,
}: {
  picked?: boolean | undefined;
  many?: boolean | undefined;
  /** Drawn in the letter's place, where that letter isn't listened for. */
  icon?: IconName | undefined;
  children: string;
}) {
  return (
    <span aria-hidden="true" data-on={picked ? "" : undefined} className="answer-key">
      {icon ? <Icon name={icon} size="xs" className="answer-key-icon" /> : <span>{children}</span>}
      {many && <Icon name="check" size="s" />}
    </span>
  );
}

/** The time left to take an answer back, running out along the foot of its sheet. */
function Drain({ going }: { going: Going }) {
  const [spent] = useState(() => Date.now() - going.at);
  if (going.wait <= 0) return null;
  return (
    <i
      data-drains=""
      className="answers-drain"
      style={{ animationDuration: `${going.wait}ms`, animationDelay: `${-Math.max(0, spent)}ms` }}
    />
  );
}

const cellUnder = (event: PointerEvent) => {
  const under = document.elementFromPoint?.(event.clientX, event.clientY) ?? null;
  const cell = under?.closest<HTMLElement>("button[data-answer]");
  return cell && event.currentTarget.contains(cell) ? Number(cell.dataset.answer) : null;
};

/** Farther than this and the hand pulled at the answer; it didn't press it. */
const PRESS_PX = 6;

interface Press {
  from: number;
  x: number;
  y: number;
  /** It went farther than a press does. */
  pulled: boolean;
  crossed: Set<number>;
  on: boolean;
}

/** A press that slides: over one-answer questions it moves the pick, over several it paints
 * them. */
function useSlide({
  options,
  picks,
  many,
  disabled,
  onPick,
  onOver,
}: {
  options: readonly string[];
  picks: readonly string[];
  many: boolean;
  disabled: boolean;
  onPick: (option: string) => void;
  onOver: (cell: string | null) => void;
}) {
  const press = useRef<Press | null>(null);
  const slid = useRef(false);
  const paint = (index: number) => {
    const option = options[index];
    if (!press.current || option === undefined || press.current.crossed.has(index)) return;
    press.current.crossed.add(index);
    if (picks.includes(option) !== press.current.on) onPick(option);
  };
  return {
    click: (option: string) => {
      if (slid.current) slid.current = false;
      else onPick(option);
    },
    on: {
      onPointerDown: (event: PointerEvent) => {
        slid.current = false;
        const from = cellUnder(event);
        const option = from === null ? undefined : options[from];
        if (event.button !== 0 || disabled || from === null || option === undefined) return;
        const { clientX: x, clientY: y } = event;
        press.current = {
          from,
          x,
          y,
          pulled: false,
          crossed: new Set(),
          on: !picks.includes(option),
        };
      },
      onPointerMove: (event: PointerEvent) => {
        const cell = cellUnder(event);
        if (cell !== null) onOver(String(cell));
        const held = press.current;
        if (held && Math.hypot(event.clientX - held.x, event.clientY - held.y) > PRESS_PX)
          held.pulled = true;
        if (!held || event.buttons !== 1 || cell === null) return;
        if (many && (cell !== held.from || held.crossed.size > 0)) {
          paint(held.from);
          paint(cell);
        }
      },
      onPointerUp: (event: PointerEvent) => {
        const held = press.current;
        press.current = null;
        if (!held) return;
        const cell = cellUnder(event);
        slid.current = held.pulled || held.crossed.size > 0;
        // The click this press ends in comes at once; the keyboard's next one is its own.
        after(0, () => {
          slid.current = false;
        });
        if (many) return;
        if (cell !== null && cell !== held.from) {
          const option = options[cell];
          if (option !== undefined) onPick(option);
        }
      },
      onPointerCancel: () => {
        press.current = null;
      },
      // Back to the answer the keyboard is on, if it is on one.
      onPointerLeave: (event: PointerEvent) => {
        const on = event.currentTarget.querySelector<HTMLElement>(":focus-visible");
        onOver(on?.dataset.answer ?? null);
      },
    },
  };
}

/** The arrows go from answer to answer, and down to the user's own words and back. */
function arrows(
  event: KeyboardEvent<HTMLElement>,
  tray: HTMLElement | null,
  rows: readonly number[],
) {
  if (!tray || event.defaultPrevented || event.metaKey || event.ctrlKey || event.altKey) return;
  if (event.shiftKey || event.nativeEvent.isComposing) return;
  const { target } = event;
  const cells = [...tray.querySelectorAll<HTMLElement>("button[data-answer]:not(:disabled)")];
  const box = tray.querySelector<HTMLInputElement>(`[data-answer="${OWN}"] input[type="text"]`);
  const go = (to: HTMLElement | null | undefined) => {
    if (!to) return;
    event.preventDefault();
    event.stopPropagation();
    to.focus();
  };
  if (target === box) {
    if (event.key === "ArrowUp" || (event.key === "ArrowLeft" && !box?.value)) go(cells.at(-1));
    if (event.key === "Escape" && cells.length > 0) go(cells[0]);
    return;
  }
  const from = cells.findIndex((cell) => cell === target);
  if (from < 0) return;
  if (event.key === "ArrowRight") go(cells[from + 1] ?? box);
  if (event.key === "ArrowLeft") go(cells[from - 1]);
  if (event.key !== "ArrowDown" && event.key !== "ArrowUp") return;
  let first = 0;
  const starts = rows.map((across) => {
    first += across;
    return first - across;
  });
  const row = starts.filter((start) => start <= from).length - 1;
  const to = row + (event.key === "ArrowDown" ? 1 : -1);
  if (to >= rows.length) return go(box);
  const across = rows[to];
  if (across === undefined) return;
  go(cells[(starts[to] ?? 0) + Math.min(across - 1, from - (starts[row] ?? 0))]);
}
