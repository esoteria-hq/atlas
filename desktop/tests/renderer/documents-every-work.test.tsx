// Every document Atlas makes reaches Documents (.scratch/home-today-output/issues/10): documents of
// Atlas's own work under their own From Atlas tab, a Subagent's file opening its root chat, and a
// Canvas with its title and the dashboard icon, opening in its frame.
import { screen, within } from "@testing-library/react";
import { expect, it } from "vitest";
import type { DocumentSummary } from "../../src/contract/generated";
import { dayKeyOf } from "../../src/renderer/lib/time";
import { FakeEngine } from "./fake-engine";
import { publishedFile } from "./fake-atlas-work";
import { openMainWindow, searchTo } from "./open-main-window";

/** A file document the engine lists, made `hoursAgo` hours ago. */
function listFile(
  engine: FakeEngine,
  doc: Pick<DocumentSummary, "kind" | "title" | "made_in" | "task_id"> & Partial<DocumentSummary>,
  name: string,
  hoursAgo = 0,
) {
  const file = publishedFile(engine, doc.task_id, name);
  const made = Date.now() / 1000 - hoursAgo * 3600;
  engine.documents.set(file.id, {
    id: file.id,
    for_date: dayKeyOf(new Date(made * 1000)),
    created_at: made,
    body: "",
    read_at: doc.kind === "document" ? made : null,
    file_id: file.id,
    file_name: name,
    ...doc,
  });
  return file;
}

async function openDocuments(engine: FakeEngine) {
  const page = await openMainWindow({ engine, served: { meetings: "engine" } });
  await searchTo(page.user, "Documents");
  return { ...page, tabs: await screen.findByRole("tablist", { name: "Kinds of document" }) };
}

it("lists Atlas's own work's documents under From Atlas, counted like the other tabs", async () => {
  const engine = new FakeEngine();
  listFile(
    engine,
    { kind: "atlas", title: "Globex timeline", made_in: "Globex went quiet", task_id: "own" },
    "Globex timeline.md",
  );
  listFile(
    engine,
    { kind: "atlas", title: "Lumen notes", made_in: "Lumen replied", task_id: "own-2" },
    "Lumen notes.md",
    30,
  );
  listFile(
    engine,
    { kind: "document", title: "Territory plan", made_in: "Planning Q4", task_id: "chat" },
    "Territory plan.md",
  );
  const { user, tabs } = await openDocuments(engine);

  expect(
    within(tabs)
      .getAllByRole("tab")
      .map((tab) => tab.textContent),
  ).toEqual(["Everything 3", "From your chats 1", "From Atlas 2"]);
  await user.click(within(tabs).getByRole("tab", { name: "From Atlas 2" }));
  const own = screen.getByRole("region", { name: "From Atlas" });
  // R51, R136: a row is the heading over where it came from; it is named by its heading, then
  // `, unread`.
  const [first] = within(own).getAllByRole("button");
  expect(first).toHaveAccessibleName("Lumen notes, unread");
  expect(first).toHaveTextContent(/^Lumen notesLumen replied/);
  expect(own).toHaveTextContent("The last seven days.");
});

it("a Subagent's file in a chat opens that chat, not the Subagent's own session", async () => {
  const engine = new FakeEngine();
  const file = listFile(
    engine,
    {
      kind: "document",
      title: "Board deck",
      made_in: "Q4 board prep",
      task_id: "helper",
      session_id: "chat-q4",
    },
    "Board deck.md",
  );
  expect(file.session_id).toBe("job-helper");
  const { user } = await openDocuments(engine);

  await user.click(within(screen.getByRole("region", { name: "Today" })).getByRole("button"));
  await user.click(await screen.findByRole("button", { name: /Open the chat/ }));

  expect(engine.requests).toContainEqual(
    expect.objectContaining({
      method: "session.resume",
      params: expect.objectContaining({ session_id: "chat-q4" }),
    }),
  );
});

it("a Canvas is listed by its title with the dashboard icon and opens in its frame", async () => {
  const engine = new FakeEngine();
  const file = listFile(
    engine,
    {
      kind: "routine",
      title: "Q4 pipeline",
      made_in: "Pipeline check",
      task_id: "run",
      routine_id: "pipeline",
      page: true,
    },
    "Q4 pipeline.canvas.tsx",
  );
  file.kind = "canvas";
  engine.canvases = [
    {
      canvas_id: "c1",
      title: "Q4 pipeline",
      version: 1,
      module: "m",
      file_id: file.id,
      updated_at: 1,
    },
  ];
  const { user } = await openDocuments(engine);

  const tile = within(screen.getByRole("region", { name: "Today" })).getByRole("button");
  // R51, R101, R136: named by its heading, then its state; the kind and where it came from are its
  // description, not on its face.
  expect(tile).toHaveAccessibleName(/^Q4 pipeline/);
  expect(tile).not.toHaveAccessibleName(/routine report/i);
  expect(tile).toHaveAccessibleDescription(/Routine report/);
  expect(tile).toHaveAccessibleDescription(/Pipeline check/);
  expect(tile.querySelector("[data-icon]")).toHaveAttribute("data-icon", "dashboard");
  await user.click(tile);

  expect(await screen.findByTitle("Q4 pipeline")).toHaveAttribute("sandbox", "allow-scripts");
});
