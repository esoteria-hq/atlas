// The side pane: how each kind of file previews, and when a file opens there by itself.
import { screen, waitFor, within } from "@testing-library/react";
import { beforeAll, describe, expect, it } from "vitest";
import type { ArtifactView } from "../../src/contract/generated";
import { colourLines } from "../../src/renderer/app/files/code-colours";
import { FakeEngine } from "./fake-engine";
import type { FakeRun } from "./fake-run";
import { engineDoes, openTeammateSession, sessionLog } from "./open-session";
import {
  NOTES,
  PIPELINE,
  PROPOSAL,
  ROCKET,
  gridRows,
  knownCard,
  openAcme,
  openPane,
  openPreview,
  pane,
  paneShows,
} from "./file-cards-world";

// pdf.js and the worker it runs in this window load on the first PDF the pane shows: once here, so
// no test's own limit pays for them.
beforeAll(async () => {
  await import("../../src/renderer/app/files/PdfPages");
  const { getDocument } = await import("pdfjs-dist");
  await getDocument({ data: new TextEncoder().encode("not a PDF") }).promise.catch(() => undefined);
}, 60_000);

describe("previews in the side pane", () => {
  beforeAll(() => colourLines("", "python"), 60_000);

  it("a web page runs in a sealed frame, its scripts allowed but nothing of Atlas's", async () => {
    const site: ArtifactView = {
      ...NOTES,
      id: "site",
      name: "acme-pilot.html",
      kind: "text",
      media_type: "text/html",
      size: "bytes of acme-pilot.html".length,
      source_path: "work/acme-pilot.html",
    };
    const { user, computer } = await openAcme("Here:\n\nMEDIA:work/acme-pilot.html", [site]);

    await openPreview(user, "acme-pilot.html");

    const frame = await within(openPane()).findByTitle("acme-pilot.html");
    expect(frame.tagName).toBe("IFRAME");
    expect(frame).toHaveAttribute("sandbox", "allow-scripts");
    expect(frame).toHaveAttribute("src", "atlas-page://page-1/");
    expect(computer.sealedPages).toEqual(["bytes of acme-pilot.html"]);

    await user.click(within(openPane()).getByRole("button", { name: "Close" }));
    await openPreview(user, "acme-pilot.html");
    expect(await within(openPane()).findByTitle("acme-pilot.html")).toHaveAttribute(
      "src",
      "atlas-page://page-2/",
    );
  });

  it("a CSV shows in the sheet grid, its first row the grid's first row", async () => {
    const numbers: ArtifactView = {
      ...NOTES,
      id: "numbers",
      name: "numbers.csv",
      kind: "text",
      media_type: "text/csv",
      source_path: "work/numbers.csv",
    };
    const { user, engine } = await openAcme("Here:\n\nMEDIA:work/numbers.csv", [numbers]);
    engine.publishedBytes.set("numbers", new TextEncoder().encode('deal,total\nAcme,"18,240"\n'));

    await openPreview(user, "numbers.csv");

    const grid = await within(openPane()).findByRole("table", { name: "numbers.csv" });
    expect(gridRows(grid)).toEqual([
      ["", "A", "B"],
      ["1", "deal", "total"],
      ["2", "Acme", "18,240"],
    ]);
    expect(within(grid).getByRole("cell", { name: "18,240" })).toHaveClass("text-right");
    expect(within(openPane()).queryByRole("tablist")).not.toBeInTheDocument();
  });

  it("a workbook shows as a sheet grid with a tab for each sheet", async () => {
    const { user, engine } = await openAcme("Here:\n\nMEDIA:work/pipeline.xlsx", [PIPELINE]);
    engine.publishedSheets.set("pipeline", [
      {
        name: "Pipeline",
        rows: [
          ["Deal", "Amount"],
          ["Acme", "18240"],
        ],
        truncated: false,
      },
      { name: "Notes", rows: [["Renews in March"]], truncated: true },
    ]);

    await openPreview(user, "pipeline.xlsx");

    const tabs = await within(openPane()).findByRole("tablist", { name: "Sheets" });
    expect(within(tabs).getByRole("tab", { name: "Pipeline" })).toHaveAttribute(
      "aria-selected",
      "true",
    );
    expect(gridRows(within(openPane()).getByRole("table", { name: "Pipeline" }))).toEqual([
      ["", "A", "B"],
      ["1", "Deal", "Amount"],
      ["2", "Acme", "18240"],
    ]);
    expect(within(openPane()).queryByText(/Download it for the rest/)).not.toBeInTheDocument();

    await user.click(within(tabs).getByRole("tab", { name: "Notes" }));

    expect(gridRows(within(openPane()).getByRole("table", { name: "Notes" }))).toEqual([
      ["", "A"],
      ["1", "Renews in March"],
    ]);
    expect(within(openPane()).getByText(/Download it for the rest/)).toBeInTheDocument();
  });

  it("a workbook the engine can't read shows its PDF pages instead", async () => {
    const { user, engine } = await openAcme("Here:\n\nMEDIA:work/pipeline.xlsx", [PIPELINE]);

    await openPreview(user, "pipeline.xlsx");

    await waitFor(() => expect(engine.calls).toContain("artifact.preview"));
    expect(engine.calls).toContain("artifact.sheets");
    expect(within(openPane()).queryByRole("table")).not.toBeInTheDocument();
  });

  it("code and plain text show numbered lines", async () => {
    const script: ArtifactView = {
      ...NOTES,
      id: "script",
      name: "sync.py",
      kind: "text",
      media_type: "text/x-python",
      source_path: "work/sync.py",
    };
    const { user, engine } = await openAcme("Here:\n\nMEDIA:work/sync.py", [script]);
    engine.publishedBytes.set("script", new TextEncoder().encode("import atlas\natlas.sync()\n"));

    await openPreview(user, "sync.py");

    const lines = await within(openPane()).findByRole("list", { name: "sync.py, line by line" });
    expect(
      within(lines)
        .getAllByRole("listitem")
        .map((l) => l.textContent),
    ).toEqual(["import atlas", "atlas.sync()"]);
  });

  it("code is coloured once the highlighter loads, and its lines read the same", async () => {
    const script: ArtifactView = {
      ...NOTES,
      id: "script",
      name: "sync.py",
      kind: "text",
      media_type: "text/x-python",
      source_path: "work/sync.py",
    };
    const { user, engine } = await openAcme("Here:\n\nMEDIA:work/sync.py", [script]);
    engine.publishedBytes.set(
      "script",
      new TextEncoder().encode("import atlas\n# Sync the deals\natlas.sync()\n"),
    );

    await openPreview(user, "sync.py");

    const lines = await within(openPane()).findByRole("list", { name: "sync.py, line by line" });
    const keyword = await within(lines).findByText("import");
    expect(keyword).toHaveStyle({ color: "#CF222E" });
    expect(
      within(lines)
        .getAllByRole("listitem")
        .map((l) => l.textContent),
    ).toEqual(["import atlas", "# Sync the deals", "atlas.sync()"]);
  }, 15_000);

  it("a markdown document keeps its headings' sizes", async () => {
    const { user, engine } = await openAcme("Here:\n\nMEDIA:work/notes.md", [NOTES]);
    engine.publishedBytes.set(
      "notes",
      new TextEncoder().encode("# Acme notes\n\nRenews in March."),
    );

    await openPreview(user, "notes.md");

    const heading = await within(openPane()).findByRole("heading", {
      level: 1,
      name: "Acme notes",
    });
    expect(heading.closest(".markdown-document")).not.toBeNull();
  });

  it("a picture opens fitted to the window, and zooms in, back to fit, or to its actual size", async () => {
    const chart: ArtifactView = {
      ...NOTES,
      id: "chart",
      name: "acme-sales.png",
      kind: "image",
      media_type: "image/png",
      size: "bytes of acme-sales.png".length,
      source_path: "work/acme-sales.png",
    };
    const { user } = await openAcme("Chart:\n\nMEDIA:work/acme-sales.png", [chart]);
    await user.click(
      await within(sessionLog()).findByRole("button", { name: "Open acme-sales.png" }),
    );

    const viewer = await screen.findByRole("dialog", { name: "acme-sales.png" });
    const zoom = within(viewer).getByRole("toolbar", { name: "Zoom" });
    const level = () => within(zoom).getByRole("status", { name: "Zoom level" });
    const fitted = level().textContent;
    await user.click(within(zoom).getByRole("button", { name: "Zoom in" }));
    expect(level().textContent).not.toBe(fitted);
    await user.keyboard("0");
    expect(level().textContent).toBe(fitted);
    await user.click(within(zoom).getByRole("button", { name: "Zoom in" }));
    await user.click(within(zoom).getByRole("button", { name: "Fit to window" }));
    expect(level().textContent).toBe(fitted);
    expect(within(zoom).getByRole("button", { name: "Actual size" })).toBeInTheDocument();
  });

  it("an Office file asks for its rendered pages first", async () => {
    const deck: ArtifactView = {
      ...PROPOSAL,
      id: "deck",
      name: "Acme deck.pptx",
      kind: "office",
      media_type: "application/vnd.openxmlformats-officedocument.presentationml.presentation",
      source_path: "work/Acme deck.pptx",
    };
    const { user, engine } = await openAcme("Here:\n\nMEDIA:work/Acme deck.pptx", [deck]);

    await openPreview(user, "Acme deck.pptx");

    await waitFor(() => expect(engine.calls).toContain("artifact.preview"));
  });
});

describe("opening by itself", () => {
  async function answerWithFile(engine: FakeEngine, run: FakeRun, file: ArtifactView) {
    engine.publishedFiles.set(file.id, { ...file, session_id: run.sessionId });
    engine.publishedBytes.set(file.id, new TextEncoder().encode(`bytes of ${file.name}`));
    await engineDoes(() => run.delta(`Done.\n\nMEDIA:${file.source_path}\n`));
    await engineDoes(() => run.complete());
  }

  it("when an answer finishes, its newest file opens into the empty pane", async () => {
    const engine = new FakeEngine();
    const { user, messageBox } = await openTeammateSession(engine);
    await user.type(messageBox(), "Make the Acme proposal{Enter}");

    await answerWithFile(engine, await engine.nextRun(), PROPOSAL);

    await waitFor(() => expect(paneShows()).toHaveAccessibleName("Showing Acme proposal.pdf"));
  });

  it("a picture an answer made shows small in it, and never opens the pane by itself", async () => {
    const engine = new FakeEngine();
    const { user, messageBox } = await openTeammateSession(engine);
    await user.type(messageBox(), "Make me an icon of a rocket{Enter}");

    await answerWithFile(engine, await engine.nextRun(), ROCKET);

    await user.click(await within(sessionLog()).findByRole("button", { name: "Open rocket.png" }));
    expect(await screen.findByRole("dialog", { name: "rocket.png" })).toBeInTheDocument();
    expect(pane()).not.toBeInTheDocument();
  });

  it("an answer that made a picture and a document offers the pane the document", async () => {
    const engine = new FakeEngine();
    const { user, messageBox } = await openTeammateSession(engine);
    await user.type(messageBox(), "Make the proposal and its cover picture{Enter}");
    const run = await engine.nextRun();
    for (const file of [PROPOSAL, ROCKET]) {
      engine.publishedFiles.set(file.id, { ...file, session_id: run.sessionId });
      engine.publishedBytes.set(file.id, new TextEncoder().encode(`bytes of ${file.name}`));
    }
    await engineDoes(() =>
      run.delta("Done.\n\nMEDIA:work/Acme proposal.pdf\nMEDIA:work/rocket.png\n"),
    );
    await engineDoes(() => run.complete());

    await waitFor(() => expect(paneShows()).toHaveAccessibleName("Showing Acme proposal.pdf"));
  });

  it("a file a live answer made without naming it gets a card at its end, and opens", async () => {
    const engine = new FakeEngine();
    const { user, messageBox } = await openTeammateSession(engine);
    await user.type(messageBox(), "Write up the notes{Enter}");
    const run = await engine.nextRun();
    engine.publishedFiles.set(NOTES.id, { ...NOTES, session_id: run.sessionId, reply_id: 7 });
    engine.publishedBytes.set(NOTES.id, new TextEncoder().encode("bytes of notes.md"));

    await engineDoes(() => run.delta("The notes are written."));
    await engineDoes(() => run.complete());

    await knownCard("notes.md");
    await waitFor(() => expect(paneShows()).toHaveAccessibleName("Showing notes.md"));
  });

  it("each live answer keeps the cards of the files it made without naming them", async () => {
    const engine = new FakeEngine();
    const { user, messageBox } = await openTeammateSession(engine);
    const made = (id: string, name: string, sessionId: string, replyId: number) => {
      engine.publishedFiles.set(id, {
        ...NOTES,
        id,
        name,
        session_id: sessionId,
        reply_id: replyId,
        source_path: `work/${name}`,
      });
      engine.publishedBytes.set(id, new TextEncoder().encode(`bytes of ${name}`));
    };
    await user.type(messageBox(), "Write up the notes{Enter}");
    const first = await engine.nextRun();
    made("notes", "notes.md", first.sessionId, 7);
    await engineDoes(() => first.delta("The notes are written."));
    await engineDoes(() => first.complete());
    await knownCard("notes.md");

    await user.type(messageBox(), "And the numbers{Enter}");
    const second = await engine.nextRun();
    made("numbers", "numbers.md", second.sessionId, 9);
    await engineDoes(() => second.delta("The numbers are in."));
    await engineDoes(() => second.complete());
    await knownCard("numbers.md");

    const answers = [...sessionLog().querySelectorAll('article[data-role="atlas"]')];
    const cardsIn = (answer: Element) =>
      within(answer as HTMLElement)
        .queryAllByRole("group")
        .map((group) => group.getAttribute("aria-label"));
    expect(answers.map(cardsIn)).toEqual([["notes.md"], ["numbers.md"]]);
  });

  it("once the user closed the pane in a session, a finished answer leaves it closed", async () => {
    const engine = new FakeEngine();
    const { user, messageBox } = await openTeammateSession(engine);
    await user.type(messageBox(), "Make the Acme proposal{Enter}");
    await answerWithFile(engine, await engine.nextRun(), PROPOSAL);
    await waitFor(() => expect(pane()).toBeInTheDocument());
    await user.click(within(openPane()).getByRole("button", { name: "Close" }));

    await user.type(messageBox(), "And the notes{Enter}");
    await answerWithFile(engine, await engine.nextRun(), NOTES);

    await knownCard("notes.md");
    expect(pane()).not.toBeInTheDocument();
  });

  it("a file the user is reading isn't replaced by a newer answer's", async () => {
    const engine = new FakeEngine();
    const { user, messageBox } = await openTeammateSession(engine);
    await user.type(messageBox(), "Make the Acme proposal{Enter}");
    await answerWithFile(engine, await engine.nextRun(), PROPOSAL);
    await waitFor(() => expect(pane()).toBeInTheDocument());

    await user.type(messageBox(), "And the notes{Enter}");
    await answerWithFile(engine, await engine.nextRun(), NOTES);

    await knownCard("notes.md");
    expect(paneShows()).toHaveAccessibleName("Showing Acme proposal.pdf");
  });
});
