// A screen's layout for the window under test, which jsdom has none of: the page (`main`) shows
// `screen` pixels and scrolls, and every part a long list draws (`long-list.tsx`, Legend List's
// boxes) is `part` pixels tall (or as tall as `heightOf` says, for parts that grow), placed where
// the list put it. Without it a long list draws nothing, since nothing is in view. `fakeLayout()`
// in a test; `scrollPageTo(y)` scrolls the page as the
// user would; `drawnRows()` is how many of its rows the list drew.
import { act, screen } from "@testing-library/react";
import { onTestFinished, vi } from "vitest";

const scrolled = new WeakMap<Element, number>();

const page = () => document.querySelector("main");

/** A box Legend List placed a part in: absolute, inside its content container's positioned child. */
const isPartBox = (element: Element): element is HTMLElement =>
  element instanceof HTMLElement &&
  element.style.position === "absolute" &&
  !!element.parentElement?.parentElement?.classList.contains("legend-list-content-container");

export function fakeLayout({
  screen = 600,
  part = 60,
  heightOf = () => part,
  stack,
  fitted = false,
}: {
  screen?: number;
  part?: number;
  /** How tall a part is now, from what it shows. */
  heightOf?: (box: HTMLElement) => number;
  /** A container drawn whole, not as a long list, whose children sit one under another, each as
   * tall as `heightOf` says (a short chat's log). */
  stack?: string;
  /** The page scrolls only as far as what it shows, as a browser's does: as tall as its long list
   * (or its stacked children), and a scroll past the end, or an end that moved up as the list
   * measured its parts, stops at the end. Without it, there is room to scroll anywhere. */
  fitted?: boolean;
} = {}) {
  onTestFinished(() => void vi.restoreAllMocks());
  moveKeepingFocus();
  const stackedHeight = (container: Element | null) =>
    [...(container?.children ?? [])].reduce(
      (sum, child) => sum + (child instanceof HTMLElement ? heightOf(child) : 0),
      0,
    );
  const contentOf = (main: Element) => {
    // A long list's parts sit in a box as tall as the list, beside its header and footer, and
    // under them the room the list pads on for a moment to scroll a part in above into place.
    const list = main.querySelector<HTMLElement>(".legend-list-content-container");
    if (list)
      return (
        Math.max(
          0,
          ...[...list.children].map((child) =>
            child instanceof HTMLElement ? Number.parseFloat(child.style.height) || 0 : 0,
          ),
        ) + (Number.parseFloat(list.style.paddingBottom) || 0)
      );
    return stack ? stackedHeight(main.querySelector(stack)) : 0;
  };
  const furthest = (main: Element) => Math.max(0, contentOf(main) - screen);
  /** How far an element is scrolled: on a fitted page, never past its end. */
  const scrollOf = (element: Element) => {
    const top = scrolled.get(element) ?? 0;
    return fitted && element === page() ? Math.max(0, Math.min(top, furthest(element))) : top;
  };
  vi.spyOn(Element.prototype, "clientHeight", "get").mockImplementation(function (this: Element) {
    return this === page() ? screen : 0;
  });
  vi.spyOn(Element.prototype, "clientWidth", "get").mockImplementation(() => 800);
  // Room to scroll anywhere, so no scroll is cut short by a height jsdom can't know; a fitted page
  // as tall as what it shows.
  vi.spyOn(Element.prototype, "scrollHeight", "get").mockImplementation(function (this: Element) {
    return fitted && this === page() ? Math.max(screen, contentOf(this)) : 1_000_000;
  });
  vi.spyOn(Element.prototype, "scrollTop", "get").mockImplementation(function (this: Element) {
    return scrollOf(this);
  });
  vi.spyOn(Element.prototype, "scrollTop", "set").mockImplementation(function (
    this: Element,
    top: number,
  ) {
    scrolled.set(this, top);
    scrolled.set(this, scrollOf(this));
    this.dispatchEvent(new Event("scroll"));
  });
  Element.prototype.scrollTo ??= () => undefined;
  vi.spyOn(Element.prototype, "scrollTo").mockImplementation(function (
    this: Element,
    to?: ScrollToOptions | number,
  ) {
    if (typeof to === "object" && to.top !== undefined) this.scrollTop = to.top;
  });
  Element.prototype.scrollBy ??= () => undefined;
  vi.spyOn(Element.prototype, "scrollBy").mockImplementation(function (
    this: Element,
    by?: ScrollToOptions | number,
  ) {
    if (typeof by === "object" && by.top !== undefined) this.scrollTop += by.top;
  });
  // A part sits where the list placed it; a stacked child under the children before it.
  const top = (box: HTMLElement) => {
    const before = [...(box.parentElement?.children ?? [])];
    if (isPartBox(box)) return placed(box);
    return before
      .slice(0, before.indexOf(box))
      .reduce((sum, child) => sum + (child instanceof HTMLElement ? heightOf(child) : 0), 0);
  };
  // A part or stacked child, and what is in it, sits as above; anything else at the page's top.
  vi.spyOn(Element.prototype, "getBoundingClientRect").mockImplementation(function (this: Element) {
    const main = page();
    if (this === main) return DOMRect.fromRect({ x: 0, y: 0, width: 800, height: screen });
    if (!main?.contains(this)) return DOMRect.fromRect({ x: 0, y: 0, width: 0, height: 0 });
    const scroll = scrollOf(main);
    const box = boxOf(this) ?? (stack ? stackedOf(this, stack) : null);
    return box
      ? DOMRect.fromRect({ x: 0, y: top(box) - scroll, width: 800, height: heightOf(box) })
      : DOMRect.fromRect({ x: 0, y: -scroll, width: 800, height: 0 });
  });
}

/** The app's Chromium moves an element with `moveBefore`, which jsdom lacks: Legend List puts its
 * parts back in order with it half a second after they move, and the part moved keeps its focus, so
 * keys the user goes on typing still land in a field it holds. jsdom moves it with `insertBefore`,
 * which drops the focus to the page mid-word. Here a moved part keeps its focus (jsdom tells it
 * focus came, which Chromium doesn't). jsdom loads a moved frame again, so a move of one is refused
 * rather than passed off as Chromium's. */
function moveKeepingFocus() {
  const element = Element.prototype;
  if ("moveBefore" in element) return;
  Object.assign(element, {
    moveBefore(this: Element, node: Node, child: Node | null) {
      if (node instanceof Element && (node.matches("iframe") || node.querySelector("iframe")))
        throw new Error("jsdom loads a moved frame again, which Chromium's moveBefore doesn't");
      const focused = document.activeElement;
      this.insertBefore(node, child);
      if (
        focused instanceof HTMLElement &&
        focused !== document.activeElement &&
        node.contains(focused)
      )
        focused.focus({ preventScroll: true });
    },
  });
  onTestFinished(() => void Reflect.deleteProperty(element, "moveBefore"));
}

/** The child of a stacked container an element is drawn in, if any. */
function stackedOf(element: Element, stack: string): HTMLElement | null {
  for (let at: Element | null = element; at?.parentElement; at = at.parentElement)
    if (at.parentElement.matches(stack))
      return at instanceof HTMLElement && !at.querySelector(".legend-list-content-container")
        ? at
        : null;
  return null;
}

/** The part box an element is drawn in, if any. */
function boxOf(element: Element): HTMLElement | null {
  for (let at: Element | null = element; at; at = at.parentElement) if (isPartBox(at)) return at;
  return null;
}

const placed = (box: HTMLElement) => Number.parseFloat(box.style.top) || 0;

/** Scrolls the page to `top`, as the user's wheel would, and lets the list draw what came in. */
export async function scrollPageTo(top: number) {
  const main = page();
  if (!main) throw new Error("No page to scroll");
  await act(async () => {
    main.scrollTop = top;
    await new Promise((resolve) => setTimeout(resolve, 50));
  });
}

/** How many rows the long list on the page drew: the list items that say where they stand among
 * the list's rows, as a screen reader finds them. */
export const drawnRows = () =>
  screen.queryAllByRole("listitem").filter((item) => item.hasAttribute("aria-posinset")).length;
