// Home folder paths: whose a `~/` path on a MEDIA: line is, the cloud computer's or the user's
// Mac's.
import { waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { ArtifactView } from "../../src/contract/generated";
import { isMacPath } from "../../src/renderer/app/session/MacFileCards";
import { inHomeFolder } from "../../src/renderer/lib/cloud-path";
import { FakeEngine } from "./fake-engine";
import { openMainWindow } from "./open-main-window";
import { openFromRail, sessionLog } from "./open-session";

const NOTES: ArtifactView = {
  id: "notes",
  task_id: "task-acme",
  session_id: "acme",
  reply_id: 2,
  name: "notes.md",
  kind: "markdown",
  media_type: "text/markdown",
  size: "bytes of notes.md".length,
  digest: "d-notes",
  created_at: 1791696600,
  source_path: "work/notes.md",
};

async function openAcme(
  answer: string,
  files: ArtifactView[],
  homeProjects: string[] = [],
  engine = new FakeEngine(),
) {
  engine.homeProjects.push(...homeProjects);
  for (const file of files) {
    engine.publishedFiles.set(file.id, file);
    engine.publishedBytes.set(file.id, new TextEncoder().encode(`bytes of ${file.name}`));
  }
  engine.seed(
    "acme",
    [
      ["rep", "Write up the Acme notes"],
      ["atlas", answer],
    ],
    "Acme",
  );
  await openMainWindow({ engine });
  await openFromRail("Acme");
}

const knownCard = (name: string) =>
  waitFor(() => {
    const found = within(sessionLog()).getByRole("group", { name });
    within(found).getByRole("button", { name: /^(Open preview|Hide)$/ });
    return found;
  });

describe("which ~/ paths are in the home folder", () => {
  it("counts the home folder's own folders, and nothing else, without the moved Projects", () => {
    for (const folder of ["chats", "routines", "uploads", "downloads", "earlier", "coding-jobs"]) {
      expect(inHomeFolder(`~/${folder}/Acme/notes.md`)).toBe(true);
    }
    expect(inHomeFolder("~/Downloads/notes.md")).toBe(false);
    expect(inHomeFolder("~/Acme/deck.pptx")).toBe(false);
    expect(inHomeFolder("/data/home/chats/notes.md")).toBe(false);
    expect(inHomeFolder("~/Atlas/coding-jobs/job-2b/repo/shot.png")).toBe(false);
  });

  it("counts a moved Project's folder by the exact name the cloud computer gave it", () => {
    const moved = new Set(["Acme (1)", "Q3 (2)", "Downloads (1)"]);

    expect(inHomeFolder("~/Acme (1)/deck.pptx", moved)).toBe(true);
    expect(inHomeFolder("~/Q3 (2)/plan.pdf", moved)).toBe(true);
    expect(inHomeFolder("~/Downloads (1)/q3.pdf", moved)).toBe(true);
    expect(inHomeFolder("~/Acme/deck.pptx", moved)).toBe(false);
    expect(inHomeFolder("~/Q3/plan.pdf", moved)).toBe(false);
    expect(isMacPath("~/Downloads/report.pdf", moved)).toBe(true);
    expect(isMacPath("~/Acme (1)/deck.pptx", moved)).toBe(false);
    expect(isMacPath("~/Acme (1)/deck.pptx")).toBe(true);
    expect(isMacPath("/Volumes/T7/deck.pptx", moved)).toBe(true);
  });
});

describe("a card for a file in the home folder", () => {
  it("finds the file by its ~/ path, never taking it for one on the Mac", async () => {
    await openAcme("Here:\n\nMEDIA:~/chats/Acme/notes.md", [
      { ...NOTES, source_path: "/data/home/chats/Acme/notes.md" },
    ]);

    expect(await knownCard("notes.md")).toBeInTheDocument();
  });

  it("finds a file in an old Project's moved folder that Atlas published, never on the Mac", async () => {
    await openAcme("Here:\n\nMEDIA:~/Acme (1)/notes.md", [
      { ...NOTES, source_path: "~/Acme (1)/notes.md" },
    ]);

    expect(await knownCard("notes.md")).toBeInTheDocument();
    expect(within(sessionLog()).queryByText("Not on this computer")).toBeNull();
  });

  it("says a file in an old Project's moved folder that Atlas didn't publish isn't available", async () => {
    await openAcme("Here:\n\nMEDIA:~/Acme (1)/deck.pptx", [], ["Acme (1)"]);

    const card = await within(sessionLog()).findByRole("group", { name: "deck.pptx" });
    await waitFor(() => expect(card).toHaveTextContent("This file isn't available"));
    expect(card).not.toHaveTextContent("Not on this computer");
  });

  it("waits for the session's files before taking a ~/ path for one on the Mac", async () => {
    const engine = new FakeEngine();
    const listAnswers: (() => void)[] = [];
    const list = engine.handlers["artifact.list"];
    engine.handlers["artifact.list"] = (params, exchange) => {
      listAnswers.push(() => list(params, exchange));
    };
    await openAcme("Here:\n\nMEDIA:~/Acme (1)/deck.pptx", [], ["Acme (1)"], engine);

    const card = await within(sessionLog()).findByRole("group", { name: "deck.pptx" });
    await waitFor(() => expect(listAnswers.length).toBeGreaterThan(0));
    const before = card.textContent;
    for (const answer of listAnswers.splice(0)) answer();

    expect(before).toContain("Opening the file");
    await waitFor(() => expect(card).toHaveTextContent("This file isn't available"));
    expect(card).not.toHaveTextContent("Not on this computer");
  });

  it("announces a file's card busy while it waits for the session's files, and not once they land", async () => {
    const engine = new FakeEngine();
    const listAnswers: (() => void)[] = [];
    const list = engine.handlers["artifact.list"];
    engine.handlers["artifact.list"] = (params, exchange) => {
      listAnswers.push(() => list(params, exchange));
    };
    await openAcme("Here:\n\nMEDIA:~/Acme (1)/deck.pptx", [], ["Acme (1)"], engine);

    const card = await within(sessionLog()).findByRole("group", { name: "deck.pptx", busy: true });
    await waitFor(() => expect(listAnswers.length).toBeGreaterThan(0));
    engine.handlers["artifact.list"] = list;
    for (const answer of listAnswers.splice(0)) answer();

    await waitFor(() => expect(card).not.toHaveAttribute("aria-busy"));
    expect(card).toHaveTextContent("This file isn't available");
  });
});
