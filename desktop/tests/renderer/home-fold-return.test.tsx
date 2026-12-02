// Rule C.6 behind Home's fold (rule-c Home (4) at 840x560 and 1024x720): a document opened from a
// row Home folds behind "N more today", then Escape back up its crumb, puts focus back on that row.
// The fold opens again for it; before, Home came back folded and focus went to another row.
import { act, screen, waitFor, within } from "@testing-library/react";
import { expect, it } from "vitest";
import { publishedFile } from "./fake-atlas-work";
import { FakeEngine } from "./fake-engine";
import { openMainWindow } from "./open-main-window";
import { dayKeyOf } from "../../src/renderer/lib/time";
import { atMidday } from "./midday";

// Its work is seeded minutes ago and read back as today's: at midnight it would be yesterday's.
atMidday();

const minutesAgo = (minutes: number) => Date.now() / 1000 - minutes * 60;

/** A routine's unread report made `minutes` ago, as the engine titles it. */
function report(engine: FakeEngine, title: string, minutes: number) {
  const routine = title.toLowerCase().replace(/\W+/g, "-");
  const file = publishedFile(engine, `${routine}-run`, `${title}.md`);
  engine.documents.set(file.id, {
    id: file.id,
    kind: "routine",
    title,
    file_name: `${title}.md`,
    page: false,
    preview: "",
    for_date: dayKeyOf(new Date()),
    created_at: minutesAgo(minutes),
    task_id: `${routine}-run`,
    body: `# ${title}\n\nThe week's numbers.`,
    made_in: routine,
    read_at: null,
    file_id: file.id,
    routine_id: routine,
  });
  return file.id;
}

const keyOf = (element: Element | null) =>
  element?.closest<HTMLElement>("[data-list-key]")?.dataset.listKey ?? null;

it("coming back from a document opened behind Home's fold reopens the fold, focus on its row", async () => {
  const engine = new FakeEngine();
  const ids = Array.from({ length: 8 }, (_, index) => report(engine, `Report ${index}`, index + 1));
  const folded = ids[7];
  const { user } = await openMainWindow({ engine, served: { meetings: "engine" } });
  const region = within(await screen.findByRole("region", { name: "Today" }));
  await region.findByRole("button", { name: /^Report 0/ });
  // The eighth is behind the fold; the fold opens it.
  expect(region.queryByRole("button", { name: /^Report 7/ })).toBeNull();
  await user.click(region.getByRole("button", { name: /^2 more today/ }));
  const row = await region.findByRole("button", { name: /^Report 7/ });
  expect(keyOf(row)).toBe(`wrote:${folded}`);
  act(() => row.focus());
  await user.keyboard("{Enter}");
  await waitFor(() => expect(screen.queryByRole("region", { name: "Today" })).toBeNull());
  // Escape follows the document's crumb back to Home (Rule B.4).
  await user.keyboard("{Escape}");
  await screen.findByRole("region", { name: "Today" });
  await waitFor(() => expect(keyOf(document.activeElement)).toBe(`wrote:${folded}`));
});
