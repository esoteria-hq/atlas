// How the Calendar is set: the month, the chosen day and the open meeting, remembered for Back.
import { useStore } from "@nanostores/react";
import { atom } from "nanostores";
import { useState } from "react";
import { useNavigator } from "../../store/nav";

/** Whether the Calendar shows a day or its week, kept while the window is open. */
type Span = "day" | "week";
const $span = atom<Span>("day");

export interface CalendarView {
  y: number;
  mo: number;
  d: number | null;
  open: string | null;
}

function seed(
  view: Readonly<Record<string, string>> | null,
  meeting: string | null,
  today: Date,
): CalendarView {
  if (view?.y && view.mo) {
    return {
      y: Number(view.y),
      mo: Number(view.mo),
      d: view.d ? Number(view.d) : null,
      open: view.open || null,
    };
  }
  return { y: today.getFullYear(), mo: today.getMonth(), d: today.getDate(), open: meeting };
}

export function useCalendarView(today: Date) {
  const navigator = useNavigator();
  const nav = useStore(navigator.$nav);
  const span = useStore($span);
  const [kept, setView] = useState(() => seed(nav.view, nav.id, today));
  const [went, setWent] = useState(0);
  // Until the user goes anywhere it stands on today, whichever day their zone, once read, says.
  const [fresh, setFresh] = useState(() => !nav.view?.y);
  const view = fresh ? { ...seed(null, nav.id, today), open: kept.open } : kept;
  const freshDay = `${view.y}-${view.mo}-${view.d}`;
  /** The day it stood on until then: closing a meeting there is no reason to go anywhere. */
  const [first, setFirst] = useState<string | null>(null);
  // A meeting the page was opened on, by its id alone: its day is found once the month is read.
  const [asked, setAsked] = useState(() => (nav.view ? null : nav.id));
  /** The lane was walked to this day, so nothing on it opens by itself. */
  const [walked, setWalked] = useState(false);
  const set = (patch: Partial<CalendarView>) => {
    const next = { ...view, ...patch };
    setView(next);
    if (fresh) setFirst(freshDay);
    setFresh(false);
    navigator.remember({
      y: String(next.y),
      mo: String(next.mo),
      d: next.d === null ? "" : String(next.d),
      open: next.open ?? "",
    });
  };
  /** Goes to a day by name, a press or a key: the lane follows it there. */
  const goTo = (patch: Partial<CalendarView>) => {
    set(patch);
    setWalked(false);
    setAsked(null);
    setWent((was) => was + 1);
  };
  const dayOf = (to: Date) => ({ y: to.getFullYear(), mo: to.getMonth(), d: to.getDate() });
  return {
    ...view,
    span,
    /** Changes when the lane should go to where this says. */
    went: `${went} ${fresh ? freshDay : (first ?? "")}`,
    asked,
    walked,
    show: (next: Span) => $span.set(next),
    set,
    /** To another month's first day; this month's is today. */
    shift: (by: number) => {
      const to = new Date(view.y, view.mo + by, 1);
      const now = to.getFullYear() === today.getFullYear() && to.getMonth() === today.getMonth();
      goTo({ ...dayOf(now ? today : to), open: null });
    },
    toToday: () => goTo({ ...dayOf(today), open: null }),
    moveTo: (to: Date, open: string | null = null) => goTo({ ...dayOf(to), open }),
    pick: (day: number, open: string | null = null) => goTo({ d: day, open }),
    /** The lane was walked into `to`; what is open on it stays open. */
    walkTo: (to: Date, open: string) => {
      set({ ...dayOf(to), open });
      setWalked(true);
      setAsked(null);
    },
  };
}
