// jsdom setup for renderer view tests: DOM matchers, a clean page and storage per test, no GPU.
import "@testing-library/jest-dom/vitest";
import { webcrypto } from "node:crypto";
Object.defineProperty(crypto, "subtle", { value: webcrypto.subtle, configurable: true });
import { cleanup, configure } from "@testing-library/react";
import { afterEach, beforeAll, vi } from "vitest";
import { forgetAsked } from "../../src/renderer/store/asked";
import { forgetFoundToday } from "../../src/renderer/store/found-today";
import { forgetGreetingDraw } from "../../src/renderer/store/home-greeted";
import { resetSyncState } from "../../src/renderer/store/sync-state";
import { forgetVoice } from "../../src/renderer/store/voice";
import { loadPages } from "../../src/renderer/app/lazy-page";
import { drawn } from "./fake-screen-view";
import { signIn } from "./open-main-window";
import { warmUp } from "./warm-up";

// Mocked here, not in a test file: this file loads the whole main window before any test runs.
vi.mock("../../src/renderer/app/screen/screen-view", () => import("./fake-screen-view"));
vi.mock("../../src/renderer/app/screen/page-view", async () => ({
  openScreenView: (await import("./fake-screen-view")).openPageView,
}));

// jsdom has no 2D canvas or layout; Radix's menus and dialogs measure and scroll what they open.
HTMLCanvasElement.prototype.getContext = () => null;
globalThis.ResizeObserver ??= class {
  observe() {}
  unobserve() {}
  disconnect() {}
};
Range.prototype.getBoundingClientRect ??= () => new DOMRect();
Element.prototype.scrollIntoView ??= () => undefined;
Element.prototype.hasPointerCapture ??= () => false;
Element.prototype.releasePointerCapture ??= () => undefined;
// jsdom has no layout, so nothing is at any point; the capsule asks where a still pointer is.
Document.prototype.elementFromPoint ??= () => null;

configure({ asyncUtilTimeout: 3_000 });

beforeAll(loadPages, 60_000);
beforeAll(async () => {
  await warmUp();
  clearPage();
  Reflect.deleteProperty(window, "atlas");
}, 60_000);

afterEach(clearPage);

function clearPage() {
  cleanup();
  // jsdom runs animation frames and moves focus off removed elements on one interval, started on
  // demand and stopped when idle. Started on a fake clock (removing the focused element does),
  // it would go with the fake timers and never run again in this file: one frame stops it first.
  if (vi.isFakeTimers()) vi.advanceTimersByTime(1000 / 60);
  drawn.length = 0;
  signIn.verdict = "signed-in";
  localStorage.clear();
  sessionStorage.clear();
  forgetAsked();
  forgetFoundToday();
  forgetGreetingDraw();
  resetSyncState();
  forgetVoice();
  vi.unstubAllGlobals();
  vi.unstubAllEnvs();
  vi.useRealTimers();
}
