// How the Calendar is set (old Atlas apps/desktop/src/renderer/views/atlas/CalendarScreen.tsx
// `View`): the month, the chosen day (none picked: today in this month, else its first busy day)
// and which meeting is open ("none": the rep closed it; none named: the day's default). Remembered
// for Back. Opened on a meeting, it chooses today with that meeting open.
import { useStore } from "@nanostores/react";
import { useState } from "react";
import { useNavigator } from "../../store/nav";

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
  const [view, setView] = useState(() => seed(nav.view, nav.id, today));
  const set = (patch: Partial<CalendarView>) => {
    const next = { ...view, ...patch };
    setView(next);
    navigator.remember({
      y: String(next.y),
      mo: String(next.mo),
      d: next.d === null ? "" : String(next.d),
      open: next.open ?? "",
    });
  };
  return {
    ...view,
    set,
    shift: (by: number) => {
      const to = new Date(view.y, view.mo + by, 1);
      set({ y: to.getFullYear(), mo: to.getMonth(), d: null, open: null });
    },
    toToday: () =>
      set({ y: today.getFullYear(), mo: today.getMonth(), d: today.getDate(), open: null }),
    moveTo: (to: Date) =>
      set({ y: to.getFullYear(), mo: to.getMonth(), d: to.getDate(), open: null }),
    pick: (day: number, open: string | null = null) => set({ d: day, open }),
  };
}
