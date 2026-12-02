// The sites scenes (FIX-SPEC-CODING-1): Make's `Sites and apps` and one project's site view, drawn
// from the typed fixture of twelve projects, because the engine cannot list jobs across chats yet
// (V79) and no seed for a finished job exists (V40 g). The fake engine keeps each job, its summary
// and its pictures (D's demo screens of Northwind's pages, demo data), and the jobs across chats are
// answered from it. Nothing is pressed but the rail's Make and, for the
// view, the project's tile; Return is never pressed in Make's box.
import type { ArtifactView } from "../src/contract/generated";
import { readCodingJobsAcrossChatsWith } from "../src/renderer/api/coding-jobs";
import { sitesFixture } from "../src/renderer/app/make/sites/sites-fixture";
import { sleep } from "../src/renderer/lib/timers";
import type { FakeEngine } from "../tests/renderer/fake-engine";

/** A demo screen D made for these projects (audit/visual/demo-sites/), as PNG bytes. */
async function screenBytes(file: string): Promise<Uint8Array> {
  const answer = await fetch(`/preview/demo-sites/${file}.png`);
  return new Uint8Array(await answer.arrayBuffer());
}

/** Seeds the twelve projects into the fake engine and answers the jobs across chats from it. */
export function seedSites(engine: FakeEngine): void {
  const now = Date.now() / 1000;
  const fixture = sitesFixture(now);
  for (const card of fixture.cards) {
    engine.codingJobs.launch(card);
    const summary = fixture.summaries[card.id];
    engine.codingJobs.work.set(card.id, {
      entries: fixture.entries[card.id] ?? [],
      ...(summary ? { summary } : {}),
    });
  }
  const ready = Promise.all(
    Object.entries(fixture.pictures).map(async ([id, screen]) => {
      const bytes = await screenBytes(screen);
      const file: ArtifactView = {
        id,
        task_id: `task-${id}`,
        session_id: "site-pictures",
        reply_id: null,
        name: `${screen}.png`,
        kind: "image",
        media_type: "image/png",
        size: bytes.length,
        digest: `d-${id}`,
        created_at: now,
      };
      engine.publishedFiles.set(id, file);
      engine.publishedBytes.set(id, bytes);
    }),
  );
  // Only the fixture's twelve: the sample world's own job is left out of these scenes.
  const ids = new Set(fixture.cards.map((card) => card.id));
  readCodingJobsAcrossChatsWith(async () => {
    await ready;
    return structuredClone(engine.codingJobs.cards.filter((card) => ids.has(card.id)));
  });
}

/** The project the view scene opens: a picture and five changes. */
const OPENED = "Pricing page";

/** Opens Make, and for the view, that project's tile. */
export async function openSites(view: boolean): Promise<void> {
  const find = async (pick: () => HTMLElement | null | undefined): Promise<HTMLElement | null> => {
    for (let tries = 0; tries < 100; tries += 1) {
      const found = pick();
      if (found) return found;
      await sleep(100);
    }
    return null;
  };
  const rail = () => [...document.querySelectorAll<HTMLElement>('nav[aria-label="Atlas"] button')];
  (
    await find(() => rail().find((one) => /^Make(,|$)/.test(one.getAttribute("aria-label") ?? "")))
  )?.click();
  if (view)
    (await find(() => document.querySelector<HTMLElement>(`[data-site="${OPENED}"]`)))?.click();
}
