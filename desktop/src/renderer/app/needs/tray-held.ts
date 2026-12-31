// A card in the hand: its picture goes with the pointer, and how it is let go decides it.
import { prefersReducedMotion } from "../../lib/reduced-motion";
import { after } from "../../lib/timers";
import { copyOf } from "./tray-cells";
import { play } from "./tray-play";

/** Let go past this, or faster than this, and the card goes. */
const FAR_PX = 84;
const FAST = 0.7;
const FLICK_PX = 28;
/** How far a card gives where it can't go. */
const GIVE_PX = 26;

/** A card that was let go and is still listed after this wasn't taken: it comes back. */
const BACK_MS = 1_500;

type Way = "yes" | "no";

/** One thing in the hand: a picture of it goes with the pointer, and its place on the lane says
 * what letting go does. */
export class Held {
  readonly key: string;
  private readonly picture: HTMLElement;
  private readonly slot: HTMLElement;
  private readonly keys: Readonly<Record<Way, HTMLButtonElement | null>>;
  private y = 0;
  private way: Way | null = null;

  constructor(private readonly cell: HTMLElement) {
    this.key = cell.dataset.needCell ?? "";
    this.keys = { yes: keyOf(cell, "yes"), no: keyOf(cell, "no") };
    this.picture = pictureOf(cell);
    this.slot = document.createElement("span");
    this.slot.className = "need-slot";
    this.slot.setAttribute("aria-hidden", "true");
    for (const way of ["yes", "no"] as const) {
      const words = this.keys[way]?.textContent?.trim();
      if (!words) continue;
      const said = document.createElement("b");
      said.dataset.way = way;
      said.textContent = words;
      this.slot.append(said);
    }
    cell.append(this.slot);
    cell.dataset.away = "";
  }

  follow(dx: number, dy: number) {
    const toward: Way = dy < 0 ? "yes" : "no";
    const gives = this.keys[toward] !== null;
    this.y = gives ? dy : Math.sign(dy) * GIVE_PX * (1 - Math.exp(-Math.abs(dy) / 60));
    this.way = gives && Math.abs(dy) > FAR_PX ? toward : null;
    this.picture.style.transform = `translate(${dx * 0.12}px, ${this.y}px)`;
    this.slot.style.setProperty("--far", String(Math.min(1, Math.abs(this.y) / FAR_PX)));
    this.slot.dataset.toward = gives ? toward : "";
    this.slot.toggleAttribute("data-armed", this.way !== null);
  }

  /** Decides it when it went far or fast enough; else it goes back. */
  letGo(decides: boolean, speed: number): Way | null {
    const flung: Way = speed < 0 ? "yes" : "no";
    const fast =
      Math.abs(speed) > FAST &&
      Math.abs(this.y) > FLICK_PX &&
      Math.sign(speed) === Math.sign(this.y) &&
      this.keys[flung] !== null;
    const way = decides ? (this.way ?? (fast ? flung : null)) : null;
    const key = way && this.keys[way];
    const { picture, slot, cell } = this;
    slot.remove();
    if (!way || !key?.isConnected || key.disabled) {
      const back = () => {
        picture.remove();
        delete cell.dataset.away;
      };
      if (prefersReducedMotion()) back();
      else
        play(picture, [{ transform: picture.style.transform }, { transform: "none" }], back, {
          duration: 260,
          easing: "cubic-bezier(0.3, 1.35, 0.5, 1)",
        });
      return null;
    }
    const box = picture.getBoundingClientRect();
    const out = way === "yes" ? -box.bottom : window.innerHeight - box.top;
    const ms = Math.min(280, Math.max(140, Math.abs(out) / Math.max(2.4, Math.abs(speed))));
    if (prefersReducedMotion()) picture.remove();
    else
      play(
        picture,
        [
          { transform: picture.style.transform, opacity: 1 },
          { transform: `translate(0, ${this.y + out}px)`, opacity: 0.2 },
        ],
        () => picture.remove(),
        { duration: ms, easing: "cubic-bezier(0.4, 0.2, 0.9, 0.8)" },
      );
    key.click();
    after(BACK_MS, () => {
      delete cell.dataset.away;
    });
    return way;
  }
}

/** A picture of `cell` over the page, in no lane, so nothing cuts it as it moves. */
function pictureOf(cell: HTMLElement): HTMLElement {
  const box = cell.getBoundingClientRect();
  const picture = document.createElement("div");
  picture.className = "need-picture";
  picture.inert = true;
  picture.setAttribute("aria-hidden", "true");
  const copy = copyOf(cell);
  copy.classList.add("need-copy");
  picture.append(copy);
  Object.assign(picture.style, {
    left: `${box.left}px`,
    top: `${box.top}px`,
    width: `${box.width}px`,
    height: `${box.height}px`,
  });
  (cell.closest("main") ?? document.body).append(picture);
  // The page may be what a fixed thing is placed by; it stands where the thing itself does.
  const at = picture.getBoundingClientRect();
  picture.style.left = `${box.left * 2 - at.left}px`;
  picture.style.top = `${box.top * 2 - at.top}px`;
  const from = cell.querySelector(".card-frame");
  const to = picture.querySelector(".card-frame");
  if (from && to) to.scrollTop = from.scrollTop;
  return picture;
}

/** The key a flick presses: a tile's own hover key, or the open card's, only where its cell says a
 * flick may (`data-flicks`). */
function keyOf(cell: HTMLElement, way: Way): HTMLButtonElement | null {
  const named = cell.querySelector<HTMLButtonElement>(`button[data-flick="${way}"]`);
  const open = cell.querySelector<HTMLElement>("[data-need]");
  const key =
    named ??
    (!open
      ? null
      : way === "no"
        ? (notNowKeys(open)[0] ?? null)
        : cell.dataset.flicks === undefined
          ? null
          : open.querySelector<HTMLButtonElement>("[data-main-key]"));
  return key && !key.disabled ? key : null;
}

const notNowKeys = (open: HTMLElement) =>
  [...open.querySelectorAll<HTMLButtonElement>("button")].filter(
    (key) => key.textContent?.trim() === "Not now",
  );

/** A press that became a drag opens nothing. */
export function noClick() {
  const stop = (event: Event) => {
    event.preventDefault();
    event.stopPropagation();
  };
  window.addEventListener("click", stop, { capture: true, once: true });
  after(0, () => window.removeEventListener("click", stop, true));
}
