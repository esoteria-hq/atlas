// The back/forward stack behind every way out of a screen.
// Ported from old Atlas apps/desktop/src/renderer/lib/nav-stack.ts.
import { type Section, TAKEOVERS } from "./nav-places";

/** What a navigation names; anything it doesn't name is cleared, never inherited. */
export interface NavOpts {
  id?: string;
  tab?: string;
  message?: string;
}

interface NavContext {
  id: string | null;
  tab: string | null;
  message: string | null;
  view: Readonly<Record<string, string>> | null;
}

export interface NavEntry extends NavContext {
  section: Section;
}

export interface NavState extends NavEntry {
  visit: number;
  opened: number;
  history: NavEntry[];
  forward: NavEntry[];
}

const BLANK: NavContext = { id: null, tab: null, message: null, view: null };

function contextOf(opts?: NavOpts): NavContext {
  return {
    id: opts?.id ?? null,
    tab: opts?.tab ?? null,
    message: opts?.message ?? null,
    view: null,
  };
}

function entryOf(state: NavState): NavEntry {
  return {
    section: state.section,
    id: state.id,
    tab: state.tab,
    message: state.message,
    view: state.view,
  };
}

export function navInit(section: Section, opts?: NavOpts): NavState {
  return { section, ...contextOf(opts), visit: 0, opened: 0, history: [], forward: [] };
}

export function navigate(state: NavState, next: Section, opts?: NavOpts): NavState {
  const context = contextOf(opts);
  if (
    next === state.section &&
    context.id === state.id &&
    context.tab === state.tab &&
    context.message === state.message
  ) {
    return { ...state, ...context, opened: state.opened + 1 };
  }
  return {
    section: next,
    ...context,
    visit: state.visit + 1,
    opened: state.opened + 1,
    history: TAKEOVERS.includes(state.section) ? state.history : [...state.history, entryOf(state)],
    forward: [],
  };
}

/**
 * The same step somewhere else: it takes the place of the current screen, so Back never lands on
 * it.
 */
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

/** A screen opened on nothing learns what it's on (a session that got its id); never a step. */
export function settle(state: NavState, id: string): NavState {
  return state.id === null ? { ...state, id } : state;
}

export function canGoBack(state: NavState): boolean {
  return state.history.length > 0;
}
