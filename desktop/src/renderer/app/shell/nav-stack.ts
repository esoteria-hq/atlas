// The back/forward stack behind every way out of a screen (old Atlas
// apps/desktop/src/renderer/lib/nav-stack.ts; old Atlas ADR-809 and ADR-1212).
//
// Back returns to where the rep came from, with the context that screen was showing (which
// person, which meeting, which tab), the way a browser's back does. A screen's structural parent
// answers only when there is no history: a deep link or a cold boot. A navigation to a different
// place is a step; landing on the same place again is not, so one Back always leaves a screen.
import { type Section, TAKEOVERS } from "./nav";

/** What a navigation names: the one thing a screen opens on (a session, a person, a meeting), and
 * the tab. Anything a navigation doesn't name is cleared, never inherited. */
export interface NavOpts {
  id?: string;
  tab?: string;
}

export interface NavContext {
  id: string | null;
  tab: string | null;
  /** How the screen was set when the rep left it (a tab picked, a row open), written by the
   * screen itself and restored by Back and forward; never named by a navigation. */
  view: Readonly<Record<string, string>> | null;
}

/** One step of the history: a screen and the context it was showing. */
export interface NavEntry extends NavContext {
  section: Section;
}

export interface NavState extends NavEntry {
  /** Bumped on every move, so a screen remounts when the rep arrives anew. */
  visit: number;
  /** Bumped by every `navigate`, the place already open included (which is no move, so `visit`
   * stays): how a screen hears that the user opened it again, as the open chat does to say it may
   * be out of date while Atlas is out of reach. */
  opened: number;
  /** Where the rep has been, oldest first. */
  history: NavEntry[];
  /** Screens left by Back or a swipe back, waiting for a swipe forward. */
  forward: NavEntry[];
}

const BLANK: NavContext = { id: null, tab: null, view: null };

function contextOf(opts?: NavOpts): NavContext {
  return { id: opts?.id ?? null, tab: opts?.tab ?? null, view: null };
}

function entryOf(state: NavState): NavEntry {
  return { section: state.section, id: state.id, tab: state.tab, view: state.view };
}

export function navInit(section: Section, opts?: NavOpts): NavState {
  return { section, ...contextOf(opts), visit: 0, opened: 0, history: [], forward: [] };
}

export function navigate(state: NavState, next: Section, opts?: NavOpts): NavState {
  const context = contextOf(opts);
  if (next === state.section && context.id === state.id && context.tab === state.tab) {
    return { ...state, ...context, opened: state.opened + 1 };
  }
  return {
    section: next,
    ...context,
    visit: state.visit + 1,
    opened: state.opened + 1,
    // A takeover is never a place to go back to.
    history: TAKEOVERS.includes(state.section) ? state.history : [...state.history, entryOf(state)],
    // A real navigation orphans the forward chain, as a browser's does.
    forward: [],
  };
}

/** The same step, somewhere else (Earlier and Later among documents of a kind): it takes the place of the screen
 * the rep is on, so Back never lands on it. */
export function replace(state: NavState, next: Section, opts?: NavOpts): NavState {
  return { ...state, section: next, ...contextOf(opts), visit: state.visit + 1 };
}

/** The Back button: the last screen in the history, else `fallback` (the screen's parent). */
export function back(state: NavState, fallback: Section): NavState {
  const previous = state.history.at(-1);
  return {
    ...(previous ?? { section: fallback, ...BLANK }),
    visit: state.visit + 1,
    opened: state.opened,
    history: state.history.slice(0, -1),
    forward: [...state.forward, entryOf(state)],
  };
}

/** The trackpad's swipe back: Back, except that an empty history goes nowhere. */
export function swipeBack(state: NavState): NavState {
  return state.history.length === 0 ? state : back(state, state.section);
}

/** The trackpad's swipe forward: re-advances through screens left by a back. */
export function swipeForward(state: NavState): NavState {
  const ahead = state.forward.at(-1);
  if (!ahead) return state;
  return {
    ...ahead,
    visit: state.visit + 1,
    opened: state.opened,
    history: [...state.history, entryOf(state)],
    forward: state.forward.slice(0, -1),
  };
}

/** A screen writes down how it is set; never a push, so one Back still leaves it. */
export function remember(state: NavState, view: Readonly<Record<string, string>>): NavState {
  return { ...state, view: { ...state.view, ...view } };
}

/** A screen opened on nothing in particular learns what it's on (a session that just got its id);
 * never a step. */
export function settle(state: NavState, id: string): NavState {
  return state.id === null ? { ...state, id } : state;
}

/** Whether Back has somewhere the rep has been to return to. */
export function canGoBack(state: NavState): boolean {
  return state.history.length > 0;
}
