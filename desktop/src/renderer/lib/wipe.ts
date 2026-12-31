// Puts a new look on the whole window from where it was asked for, outward (wipe.css).
import { flushSync } from "react-dom";
import { prefersReducedMotion } from "./reduced-motion";
import "./wipe.css";

export function wipeFrom(from: HTMLElement, wear: () => void): void {
  if (typeof document.startViewTransition !== "function" || prefersReducedMotion()) return wear();
  const root = document.documentElement;
  const box = from.getBoundingClientRect();
  const x = box.left + box.width / 2;
  const y = box.top + box.height / 2;
  const far = Math.hypot(Math.max(x, innerWidth - x), Math.max(y, innerHeight - y));
  root.dataset.themeWipe = "";
  root.style.setProperty("--wipe-x", `${x}px`);
  root.style.setProperty("--wipe-y", `${y}px`);
  root.style.setProperty("--wipe-far", `${far}px`);
  const done = () => delete root.dataset.themeWipe;
  document.startViewTransition(() => flushSync(wear)).finished.then(done, done);
}
