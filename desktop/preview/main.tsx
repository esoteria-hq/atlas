// The browser preview: the real main window over the renderer tests' fake engine, seeded with the
// sample world (world.ts) and acting on its own (engine-acts.ts), with window.atlas the tests' fake
// bridge (bridge.ts) as the address's scene sets it (scenes.ts). `bun run preview` serves it.
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { Capsule } from "../src/renderer/app/capsule/Capsule";
import { engineSources } from "../src/renderer/api/engine-sources";
import { MainWindow } from "../src/renderer/app/MainWindow";
import { sleep } from "../src/renderer/lib/timers";
import { FakeCompose } from "../tests/renderer/fake-bridge";
import { FakeEngine } from "../tests/renderer/fake-engine";
import { previewBridge } from "./bridge";
import { capsuleBridge, meetingBridge, workingBridge } from "./capsule";
import { actLikeTheEngine } from "./engine-acts";
import { EMPTY } from "./samples/empty";
import { SAMPLES } from "./samples/sample";
import { computerIn, sceneOf, worldIn } from "./scenes";
import { previewSources } from "./sources";
import { seedWorld } from "./world";
import { openSites } from "./world-sites";

const scene = sceneOf(location.search);
const engine = new FakeEngine();
const computer = computerIn(scene);
// First run starts from nothing: no chat, no card, no mailbox, discovery waiting for mail.
if (scene === "first-run") {
  engine.discovery = { ...engine.discovery, state: "waiting" };
} else seedWorld(engine, computer);
worldIn(scene, engine);
actLikeTheEngine(engine);
const compose = new FakeCompose();
Object.assign(window, {
  WebSocket: engine.WebSocket,
  atlas: previewBridge(scene, computer, compose),
});
// For poking at the world from the browser's console: `engine.cards`, `engine.waiting(card)`, and
// `say("send it")` as Compose would over Atlas's window, resolving with what the window did.
Object.assign(window, { engine, say: (words: string) => compose.say(words) });

const root = document.getElementById("root");
if (!root) throw new Error("index.html is missing #root");
// The capsule scenes show the capsule's window instead of the main window.
const inCapsule = scene.startsWith("capsule");
if (scene === "capsule-working") Object.assign(window, { atlas: workingBridge() });
else if (scene.startsWith("capsule-meeting"))
  Object.assign(window, { atlas: meetingBridge(scene.slice("capsule-meeting-".length)) });
else if (inCapsule) Object.assign(window, { atlas: capsuleBridge(engine, scene !== "capsule") });
createRoot(root).render(
  <StrictMode>
    {inCapsule ? (
      <Capsule />
    ) : (
      <MainWindow
        sources={(client) =>
          // First run has nothing yet: no sample meeting, routine or document either.
          scene === "first-run"
            ? {
                ...engineSources(client, { proactivity: true }),
                ...SAMPLES.account,
                ...SAMPLES.files,
                ...SAMPLES.reminders,
                ...EMPTY.meetings,
                ...EMPTY.routines,
                ...EMPTY.documents,
                backs: { proactivity: true },
              }
            : previewSources(client, engine)
        }
      />
    )}
  </StrictMode>,
);

/** The acting-starter scene: opens Sales and presses the tile of a start that acts in HubSpot, as
 * the user would. Against the preview's fake engine; nothing is sent, and the press only fills the
 * box: Return is never pressed. */
async function seedActingStarter(): Promise<void> {
  const find = async (pick: () => HTMLElement | undefined): Promise<HTMLElement | null> => {
    for (let tries = 0; tries < 100; tries += 1) {
      const found = pick();
      if (found) return found;
      await sleep(100);
    }
    return null;
  };
  const rail = () => [...document.querySelectorAll<HTMLElement>('nav[aria-label="Atlas"] button')];
  (
    await find(() => rail().find((one) => /^Sales(,|$)/.test(one.getAttribute("aria-label") ?? "")))
  )?.click();
  (
    await find(
      () =>
        document.querySelector<HTMLElement>('[data-starter-tile="Quiet big deals chased"]') ??
        undefined,
    )
  )?.click();
}
if (scene === "acting-starter") void seedActingStarter();
if (scene === "sites" || scene === "site-view") void openSites(scene === "site-view");
