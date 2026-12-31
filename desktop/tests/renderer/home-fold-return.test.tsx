// A document opened from a row behind Home's fold puts focus back on that row when Escape closes
// it.
import { act, screen, waitFor, within } from "@testing-library/react";
import { expect, it } from "vitest";
import { publishedFile } from "./fake-atlas-work";
import { FakeEngine } from "./fake-engine";
import { pressLeaf } from "./home-today-world";
import { openMainWindow } from "./open-main-window";
import { dayKeyOf } from "../../src/renderer/lib/time";
import { atMidday } from "./midday";

atMidday();

const minutesAgo = (minutes: number) => Date.now() / 1000 - minutes * 60;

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
  const region = within(await screen.findByRole("region", { name: "Updates" }));
  await region.findByRole("button", { name: /^Report 0/ });
  expect(region.queryByRole("button", { name: /^Report 7/ })).toBeNull();
  await pressLeaf(user, region.getByRole("button", { name: /^2 more today/ }));
  const row = await region.findByRole("button", { name: /^Report 7/ });
  expect(keyOf(row)).toBe(`wrote:${folded}`);
  act(() => row.focus());
  await user.keyboard("{Enter}");
  await waitFor(() => expect(screen.queryByRole("region", { name: "Updates" })).toBeNull());
  await user.keyboard("{Escape}");
  await screen.findByRole("region", { name: "Updates" });
  await waitFor(() => expect(keyOf(document.activeElement)).toBe(`wrote:${folded}`));
});
