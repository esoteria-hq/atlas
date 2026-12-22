// The Library and Make are two doors to one set of pieces: a pin made on either shows on both, an
// app's own screenshots are never loose files, and closing goes back to where a thing was opened.
import { screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import type { ArtifactView } from "../../src/contract/generated";
import { buildUnifiedLibrary } from "../../src/renderer/app/library/library-model";
import { pieceHolding, pinIdsOf, piecesFrom } from "../../src/renderer/app/make/pieces";
import { resetSyncState } from "../../src/renderer/store/sync-state";
import { FakeEngine } from "./fake-engine";
import { acrossChats } from "./make-sites-fixtures";
import { openMake, publish } from "./make-world";

afterEach(() => {
  resetSyncState();
  acrossChats(null);
});

const JOB = {
  id: "job-1",
  session_id: "chat-app",
  title: "Build pricing calculator",
  agent: "atlas",
  where: "cloud_computer",
  project: "pricing-calculator",
  state: "done",
  started_at: Math.floor(Date.now() / 1000) - 120,
} as const;

it("a piece pinned on Make is pinned in the Library, and unpinned there is unpinned here", async () => {
  const engine = new FakeEngine();
  publish(engine, { name: "Q4 recap.pptx", kind: "office" });
  const { user } = await openMake(engine);
  await user.click(await screen.findByRole("button", { name: "Pin item" }));
  await user.click(screen.getByRole("button", { name: "Library" }));
  const pinned = await screen.findByRole("region", { name: "Pinned" });
  await user.click(within(pinned).getByRole("button", { name: /^Unpin / }));
  await waitFor(() => expect(screen.queryByRole("region", { name: "Pinned" })).toBeNull());
  await user.click(screen.getByRole("button", { name: "Create" }));
  await user.click(await screen.findByRole("menuitem", { name: "Deck" }));
  expect(await screen.findByRole("button", { name: "Pin item" })).toBeInTheDocument();
});

it("an app opened from the Library closes, back to the Library", async () => {
  acrossChats([JOB]);
  const { user } = await openMake(new FakeEngine());
  await user.click(screen.getByRole("button", { name: "Library" }));
  await user.click(await screen.findByRole("button", { name: /^(App )?pricing-calculator/ }));
  await user.click(await screen.findByRole("button", { name: /^Close/ }));
  expect(await screen.findByRole("heading", { level: 1, name: "Library" })).toBeVisible();
});

it("a piece opened from the Library closes back to it, and one opened on Make stays on Make", async () => {
  const engine = new FakeEngine();
  publish(engine, { name: "Q4 recap.pptx", kind: "office" });
  const { user } = await openMake(engine);
  await user.click(screen.getByRole("button", { name: "Library" }));
  await user.click(await screen.findByRole("button", { name: /^(Deck )?Q4 recap/ }));
  await user.click(await screen.findByRole("button", { name: /^Close/ }));
  expect(await screen.findByRole("heading", { level: 1, name: "Library" })).toBeVisible();

  await user.click(screen.getByRole("button", { name: "Create" }));
  await user.click(await screen.findByRole("menuitem", { name: "Deck" }));
  await user.click(await screen.findByRole("button", { name: /^Q4 recap\.pptx,/ }));
  await user.click(await screen.findByRole("button", { name: /^Close/ }));
  expect(await screen.findByRole("heading", { level: 1, name: "Make" })).toBeVisible();
});

it("an app's screenshots are not files of their own", () => {
  const shot = { id: "shot", name: "home.png", kind: "image", created_at: 1 } as ArtifactView;
  const own = { id: "own", name: "Hero.png", kind: "image", created_at: 2 } as ArtifactView;
  const items = buildUnifiedLibrary({
    files: [shot, own],
    docs: [],
    jobs: [{ ...JOB, artifacts: [{ kind: "image", file_id: "shot" }] }] as never,
  });
  expect(items.map((item) => item.title)).toEqual(["pricing-calculator", "Hero"]);
});

it("a rewritten file opens with its older versions, and keeps its pin as it is rewritten", () => {
  const at = (id: string, created_at: number) =>
    ({ id, name: "notes.md", kind: "markdown", session_id: "chat", created_at }) as ArtifactView;
  const files = [at("new", 3), at("old", 1), { ...at("else", 2), name: "todo.md" }];
  expect(pieceHolding(files, "new")?.versions.map((one) => one.id)).toEqual(["new", "old"]);

  const deck = (id: string, created_at: number) =>
    ({ id, name: "Q4.pptx", kind: "office", session_id: "chat", created_at }) as ArtifactView;
  const [before] = piecesFrom([deck("one", 1)], []);
  const [now] = piecesFrom([deck("two", 2), deck("one", 1)], []);
  if (!before || !now) throw new Error("no piece");
  expect(pinIdsOf(now)).toContain(pinIdsOf(before)[0]);
});
