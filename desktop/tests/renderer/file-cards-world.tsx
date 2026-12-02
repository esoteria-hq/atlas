// The world file-cards.test.tsx draws on: the files Atlas published for the Acme chat, the chat
// opened with an answer naming them, and how a test finds a file's card and the side pane.
import { screen, waitFor, within } from "@testing-library/react";
import type { ArtifactView } from "../../src/contract/generated";
import { FakeEngine } from "./fake-engine";
import { openMainWindow } from "./open-main-window";
import { openFromRail, sessionLog } from "./open-session";

export const PROPOSAL: ArtifactView = {
  id: "proposal",
  task_id: "task-acme",
  session_id: "acme",
  reply_id: 2,
  name: "Acme proposal.pdf",
  kind: "pdf",
  media_type: "application/pdf",
  size: 240 * 1024,
  digest: "d-proposal",
  created_at: 1791696600,
  source_path: "work/Acme proposal.pdf",
};

/** The Acme session, its answer `answer`, with `files` published for it. */
export async function openAcme(
  answer: string,
  files: ArtifactView[] = [PROPOSAL],
  engine = new FakeEngine(),
) {
  // Each file's bytes are its name's words; a file's size says how many there are.
  for (const file of files) {
    engine.publishedFiles.set(file.id, file);
    engine.publishedBytes.set(file.id, new TextEncoder().encode(`bytes of ${file.name}`));
  }
  engine.seed(
    "acme",
    [
      ["rep", "Make the Acme proposal as a PDF"],
      ["atlas", answer],
    ],
    "Acme",
  );
  const page = await openMainWindow({ engine });
  await openFromRail("Acme");
  return { ...page, engine };
}

export const NOTES: ArtifactView = {
  ...PROPOSAL,
  id: "notes",
  name: "notes.md",
  kind: "markdown",
  media_type: "text/markdown",
  size: "bytes of notes.md".length,
  digest: "d-notes",
  source_path: "work/notes.md",
};

export const PIPELINE: ArtifactView = {
  ...PROPOSAL,
  id: "pipeline",
  name: "pipeline.xlsx",
  kind: "office",
  media_type: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
  source_path: "work/pipeline.xlsx",
};

export const ROCKET: ArtifactView = {
  ...PROPOSAL,
  id: "rocket",
  name: "rocket.png",
  kind: "image",
  media_type: "image/png",
  size: "bytes of rocket.png".length,
  digest: "d-rocket",
  source_path: "work/rocket.png",
};

/** A sheet grid's rows as the user reads them: the letters, then each row's number and cells. */
export const gridRows = (grid: HTMLElement) =>
  within(grid)
    .getAllByRole("row")
    .map((row) => Array.from(row.children, (cell) => cell.textContent));

export const card = (name: string) => screen.getByRole("group", { name });
/** `name`'s card once it knows its file (until then a card that says it is opening the file). */
export const knownCard = (name: string) =>
  waitFor(() => {
    const found = within(sessionLog()).getByRole("group", { name });
    within(found).getByRole("button", { name: /^(Open preview|Hide)$/ });
    return found;
  });
/** Opens `name` from its card, once the card knows its file. */
export const openPreview = async (user: { click: (e: Element) => Promise<void> }, name: string) =>
  user.click(within(await knownCard(name)).getByRole("button", { name: "Open preview" }));
export const pane = () => screen.queryByRole("complementary", { name: "Preview" });
export const openPane = () => screen.getByRole("complementary", { name: "Preview" });
export const paneShows = () => within(openPane()).getByRole("button", { name: /^Showing / });
