// jsdom setup for renderer view tests: DOM matchers, a clean page and storage per test, no GPU,
// and the Screen's drawing stood in for (`fake-screen-view.ts`).
import "@testing-library/jest-dom/vitest";
import { webcrypto } from "node:crypto";
Object.defineProperty(crypto, "subtle", { value: webcrypto.subtle, configurable: true });
import { cleanup, configure } from "@testing-library/react";
import { afterEach, beforeAll, vi } from "vitest";
import { forgetFoundToday } from "../../src/renderer/store/found-today";
import { forgetGreetingDraw } from "../../src/renderer/store/home-greeted";
import { forgetVoice } from "../../src/renderer/store/voice";
import { loadPages } from "../../src/renderer/app/lazy-page";
import { drawn } from "./fake-screen-view";
import { signIn } from "./open-main-window";
import { warmUp } from "./warm-up";

// Mocked here, not in a test file: this file loads the whole main window before any test runs.
vi.mock("../../src/renderer/app/screen/screen-view", () => import("./fake-screen-view"));

// jsdom has no 2D canvas or layout; Radix's menus and dialogs measure and scroll what they open.
HTMLCanvasElement.prototype.getContext = () => null;
globalThis.ResizeObserver ??= class {
  observe() {}
  unobserve() {}
  disconnect() {}
};
Element.prototype.scrollIntoView ??= () => undefined;
Element.prototype.hasPointerCapture ??= () => false;
Element.prototype.releasePointerCapture ??= () => undefined;
// With no layout nothing is at any point; the capsule asks where a still pointer is (P-R206).
Document.prototype.elementFromPoint ??= () => null;

// A `findBy…`, `waitFor` or `eventually` waits three seconds, not one: the window reads much of
// what it shows again every second, and on a machine running several suites that read can land
// after a one-second wait gave up; a wait that passes returns as soon as it does.
configure({ asyncUtilTimeout: 3_000 });

// The pages the window loads lazily are loaded with it here, so no test waits on a page's import,
// and the window is gone over once so no test runs its code cold (`warm-up.tsx`).
beforeAll(loadPages, 60_000);
beforeAll(async () => {
  await warmUp();
  clearPage();
  // A file's first test finds the page as it was: no window.atlas until it opens a window.
  Reflect.deleteProperty(window, "atlas");
}, 60_000);

afterEach(clearPage);

function clearPage() {
  cleanup();
  drawn.length = 0;
  signIn.verdict = "signed-in";
  localStorage.clear();
  sessionStorage.clear();
  forgetFoundToday();
  forgetGreetingDraw();
  forgetVoice();
  vi.unstubAllGlobals();
  vi.unstubAllEnvs();
  vi.useRealTimers();
}
