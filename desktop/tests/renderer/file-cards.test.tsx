// File cards: each file Atlas names on a MEDIA: line is a card in its reply, opened beside the
// chat in the side pane.
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { ArtifactView } from "../../src/contract/generated";
import { FakeEngine } from "./fake-engine";
import { openMainWindow, statuses } from "./open-main-window";
import type { FakeRun } from "./fake-run";
import { engineDoes, openFromRail, openSessionPage, sessionLog } from "./open-session";

import {
  NOTES,
  PIPELINE,
  PROPOSAL,
  ROCKET,
  card,
  gridRows,
  knownCard,
  openAcme,
  openPane,
  openPreview,
  pane,
  paneShows,
} from "./file-cards-world";

describe("file cards", () => {
  it("each MEDIA: line in an answer is a card for that file, where Atlas wrote it", async () => {
    await openAcme(
      "The proposal is ready.\n\nMEDIA:work/Acme proposal.pdf\nMEDIA:work/gone.pdf\n\nWant me to email Dana?",
    );

    const proposal = await knownCard("Acme proposal.pdf");
    expect(within(proposal).getByText("PDF · 240 KB")).toBeInTheDocument();
    expect(within(proposal).getByRole("button", { name: "Open preview" })).toBeInTheDocument();
    expect(
      within(proposal).getByRole("button", { name: "Download Acme proposal.pdf" }),
    ).toBeInTheDocument();
    expect(within(card("gone.pdf")).getByText("This file isn't available")).toBeInTheDocument();
    expect(within(sessionLog()).queryByText(/MEDIA:/)).not.toBeInTheDocument();
    const words = sessionLog().textContent ?? "";
    expect(words.indexOf("The proposal is ready.")).toBeLessThan(
      words.indexOf("Acme proposal.pdf"),
    );
    expect(words.indexOf("gone.pdf")).toBeLessThan(words.indexOf("Want me to email Dana?"));
  });
});

describe("a file whose checks didn't pass", () => {
  const checks = {
    structure: "passed",
    content: "passed",
    calculation: "not_applicable",
    pages: 2,
    warnings: [] as string[],
  } as const;

  it("says on its card that it is unfinished, and why", async () => {
    await openAcme("Here it is.\n\nMEDIA:work/Acme proposal.pdf\nMEDIA:work/pipeline.xlsx", [
      { ...PROPOSAL, verification: { ...checks, layout: "failed" } },
      { ...PIPELINE, verification: { ...checks, layout: "unavailable" } },
    ]);

    const proposal = await knownCard("Acme proposal.pdf");
    expect(within(proposal).getByText("Unfinished: its checks failed")).toBeInTheDocument();
    const pipeline = await knownCard("pipeline.xlsx");
    expect(within(pipeline).getByText("Unfinished: not checked")).toBeInTheDocument();
  });

  it("a file whose checks passed says nothing more", async () => {
    await openAcme("Here it is.\n\nMEDIA:work/Acme proposal.pdf", [
      { ...PROPOSAL, verification: { ...checks, layout: "passed" } },
    ]);

    const proposal = await knownCard("Acme proposal.pdf");
    expect(within(proposal).queryByText(/Unfinished/)).not.toBeInTheDocument();
  });
});

describe("pictures", () => {
  it("show small in the answer, and open large in the middle of the window", async () => {
    const create = vi.fn(() => "blob:acme-sales");
    class PreviewURL extends URL {
      static createObjectURL = create;
      static revokeObjectURL = vi.fn();
    }
    vi.stubGlobal("URL", PreviewURL);
    try {
      const chart: ArtifactView = {
        ...NOTES,
        id: "chart",
        name: "acme-sales.png",
        kind: "image",
        media_type: "image/png",
        size: "bytes of acme-sales.png".length,
        source_path: "work/acme-sales.png",
      };
      const { user } = await openAcme("Here's the chart.\n\nMEDIA:work/acme-sales.png", [chart]);

      const picture = await within(sessionLog()).findByRole("button", {
        name: "Open acme-sales.png",
      });
      const shown = within(picture).getByRole("img", { name: "acme-sales.png" });
      await waitFor(() => expect(shown).toHaveAttribute("src", "blob:acme-sales"));

      await user.click(picture);
      const viewer = await screen.findByRole("dialog", { name: "acme-sales.png" });
      expect(within(viewer).getByRole("button", { name: "Download" })).toBeInTheDocument();
      expect(within(viewer).getByRole("button", { name: "Close picture" })).toBeInTheDocument();
      // Its caption under it, as Grok Bot's viewer has.
      expect(within(viewer).getByRole("figure", { name: "acme-sales.png" })).toBeInTheDocument();
      // Escape closes it, and the side pane never opened.
      await user.keyboard("{Escape}");
      expect(screen.queryByRole("dialog", { name: "acme-sales.png" })).toBeNull();
      expect(screen.queryByRole("complementary", { name: "Preview" })).toBeNull();

      // Under it, the line every file card has: its name, View and Download.
      const card = within(sessionLog()).getByRole("group", { name: "acme-sales.png" });
      await user.click(within(card).getByRole("button", { name: "View" }));
      expect(await screen.findByRole("dialog", { name: "acme-sales.png" })).toBeInTheDocument();
      expect(
        within(card).getByRole("button", { name: "Download acme-sales.png" }),
      ).toBeInTheDocument();
    } finally {
      vi.unstubAllGlobals();
    }
  });
});

describe("the picture viewer", () => {
  it("steps between the chat's pictures with ‹ › and the arrow keys", async () => {
    const picture = (id: string, name: string): ArtifactView => ({
      ...NOTES,
      id,
      name,
      kind: "image",
      media_type: "image/png",
      size: name.length,
      source_path: `work/${name}`,
    });
    const { user } = await openAcme("Two charts.\n\nMEDIA:work/q3.png\nMEDIA:work/q4.png", [
      picture("q3", "q3.png"),
      picture("q4", "q4.png"),
    ]);

    await user.click(await within(sessionLog()).findByRole("button", { name: "Open q3.png" }));
    const viewer = await screen.findByRole("dialog", { name: "q3.png" });
    expect(viewer).toHaveTextContent("1 of 2");
    await user.click(within(viewer).getByRole("button", { name: "Next picture" }));
    expect(await screen.findByRole("dialog", { name: "q4.png" })).toHaveTextContent("2 of 2");
    await user.keyboard("{ArrowLeft}");
    expect(await screen.findByRole("dialog", { name: "q3.png" })).toBeInTheDocument();
  });
});

describe("a card matches its file however the path is spelled", () => {
  it("finds a file published as ./work/… from a MEDIA: line naming the full path", async () => {
    const task = `/data/tasks/${"a".repeat(64)}`;
    await openAcme(`Here:\n\nMEDIA:${task}/work/notes.md`, [
      { ...NOTES, source_path: "./work/notes.md" },
    ]);

    expect(await knownCard("notes.md")).toBeInTheDocument();
    expect(within(sessionLog()).getAllByRole("group", { name: "notes.md" })).toHaveLength(1);
  });
});

describe("a MEDIA: line that retypes a file's name", () => {
  // Seen 2026-10-20: Atlas published work/ABM_Prospecting_Phase1_Checkpoint.xlsx and named
  // MEDIA:work/ABMProspectingPhase1Checkpoint.xlsx, so the answer showed "This file isn't
  // available" twice beside the real file's card.
  const checkpoint: ArtifactView = {
    ...PIPELINE,
    id: "checkpoint",
    name: "ABM_Prospecting_Phase1_Checkpoint.xlsx",
    source_path: "work/ABM_Prospecting_Phase1_Checkpoint.xlsx",
  };

  it("is the card for the one file in that folder named so but for case and separators", async () => {
    await openAcme(
      "Phase 1 is complete.\n\nMEDIA:work/ABMProspectingPhase1Checkpoint.xlsx\n\nContinue?",
      [checkpoint],
    );

    expect(await knownCard("ABM_Prospecting_Phase1_Checkpoint.xlsx")).toBeInTheDocument();
    expect(
      within(sessionLog()).getAllByRole("group", {
        name: "ABM_Prospecting_Phase1_Checkpoint.xlsx",
      }),
    ).toHaveLength(1);
    expect(within(sessionLog()).queryByText("This file isn't available")).not.toBeInTheDocument();
  });

  it("stays unavailable when two files fit it equally", async () => {
    await openAcme("Here:\n\nMEDIA:work/ABMCheckpoint.xlsx", [
      {
        ...checkpoint,
        id: "one",
        name: "ABM_Checkpoint.xlsx",
        source_path: "work/ABM_Checkpoint.xlsx",
      },
      {
        ...checkpoint,
        id: "two",
        name: "abm-checkpoint.xlsx",
        source_path: "work/abm-checkpoint.xlsx",
      },
    ]);

    await knownCard("ABM_Checkpoint.xlsx");
    expect(
      within(card("ABMCheckpoint.xlsx")).getByText("This file isn't available"),
    ).toBeInTheDocument();
  });
});

describe("the files an answer made without naming them", () => {
  it("get cards at the end of the answer, and a named file isn't shown twice", async () => {
    const numbers: ArtifactView = {
      ...NOTES,
      id: "numbers",
      name: "numbers.csv",
      kind: "text",
      media_type: "text/csv",
      source_path: "work/numbers.csv",
    };
    await openAcme("The proposal:\n\nMEDIA:work/Acme proposal.pdf\n\nThat's everything.", [
      PROPOSAL,
      numbers,
    ]);

    await knownCard("numbers.csv");
    expect(within(sessionLog()).getAllByRole("group", { name: "Acme proposal.pdf" })).toHaveLength(
      1,
    );
    const words = sessionLog().textContent ?? "";
    expect(words.indexOf("That's everything.")).toBeLessThan(words.indexOf("numbers.csv"));
  });

  it("a file Atlas sent by its id is its message's card, not one more at the end", async () => {
    // A helper's deck, handed to the chat as SendToUser attached it by its id.
    const deck: ArtifactView = { ...PIPELINE, id: "5a32bd60", name: "Pricing.pptx" };
    const engine = new FakeEngine();
    engine.publishedFiles.set(deck.id, { ...deck, source_path: null });
    engine.publishedBytes.set(deck.id, new TextEncoder().encode("bytes of the deck"));
    engine.seed(
      "acme",
      [
        ["rep", "Make me a pricing deck"],
        [
          "atlas",
          "Here's the deck.",
          [
            {
              kind: "message",
              tool_call_id: "send-1",
              type: "attachment",
              content: "",
              images: [],
              attachment: { path: deck.id, alt: "" },
              voice_memo: false,
            },
            {
              kind: "message",
              tool_call_id: "send-2",
              type: "text",
              content: "Here's the deck.",
              images: [],
              attachment: null,
              voice_memo: false,
            },
          ],
        ],
      ],
      "Acme",
    );
    await openMainWindow({ engine });
    await openFromRail("Acme");

    const deckCard = await knownCard("Pricing.pptx");
    expect(within(sessionLog()).getAllByRole("group", { name: "Pricing.pptx" })).toHaveLength(1);
    expect(within(sessionLog()).queryByText("This file isn't available")).not.toBeInTheDocument();
    // The user, 2026-11-06: a sent file's card sat in a grey message box while an answer's own
    // file cards didn't. Every file card in a chat stands on its own, outside the words' box.
    expect(deckCard.closest('[data-message="atlas"]')).toBeNull();
    expect(
      within(sessionLog()).getByText("Here's the deck.").closest('[data-message="atlas"]'),
    ).not.toBeNull();
  });

  it("show one card for a file made again under its name, the newest", async () => {
    // The engine lists a session's files newest first.
    const checks = {
      structure: "passed",
      content: "passed",
      layout: "passed",
      calculation: "not_applicable",
      pages: 4,
      warnings: [] as string[],
    } as const;
    const deck: ArtifactView = {
      ...PIPELINE,
      id: "deck-2",
      name: "Pricing.pptx",
      source_path: null,
      verification: checks,
    };
    const first: ArtifactView = {
      ...deck,
      id: "deck-1",
      verification: { ...checks, layout: "failed" },
    };
    await openAcme("Here's the deck.", [deck, first]);

    await knownCard("Pricing.pptx");
    expect(within(sessionLog()).getAllByRole("group", { name: "Pricing.pptx" })).toHaveLength(1);
    expect(within(card("Pricing.pptx")).queryByText(/Unfinished/)).not.toBeInTheDocument();
  });
});

describe("Copy on an answer", () => {
  it("gives its words without the MEDIA: lines", async () => {
    const { user } = await openAcme(
      "The proposal is ready.\n\nMEDIA:work/Acme proposal.pdf\n\nWant me to email Dana?",
    );
    await knownCard("Acme proposal.pdf");

    const answer = sessionLog().querySelector<HTMLElement>('article[data-role="atlas"]');
    if (!answer) throw new Error("no answer");
    await user.click(within(answer).getByRole("button", { name: "Copy" }));

    expect(await navigator.clipboard.readText()).toBe(
      "The proposal is ready.\n\nWant me to email Dana?",
    );
  });
});

describe("the side pane", () => {
  // The user, 2026-11-06: beside a preview the chat is narrow, and keys beside each message
  // squeezed its words into a tall thin box.
  it("while a preview shows, the keys beside each message step aside, and come back once it closes", async () => {
    const { user } = await openAcme("Both:\n\nMEDIA:work/Acme proposal.pdf\nMEDIA:work/notes.md", [
      PROPOSAL,
      NOTES,
    ]);
    const editKeys = () =>
      within(sessionLog()).queryAllByRole("button", { name: "Edit message", hidden: true });
    expect(editKeys()).not.toHaveLength(0);

    await openPreview(user, "notes.md");
    expect(paneShows()).toHaveAccessibleName("Showing notes.md");
    expect(editKeys()).toHaveLength(0);

    await user.click(within(card("notes.md")).getByRole("button", { name: "Hide" }));
    expect(editKeys()).not.toHaveLength(0);
  });

  it("Open preview shows the file beside the chat, and Hide puts it away", async () => {
    const { user } = await openAcme("Both:\n\nMEDIA:work/Acme proposal.pdf\nMEDIA:work/notes.md", [
      PROPOSAL,
      NOTES,
    ]);
    expect(pane()).not.toBeInTheDocument();

    await openPreview(user, "notes.md");
    const notes = card("notes.md");
    expect(paneShows()).toHaveAccessibleName("Showing notes.md");
    expect(await within(openPane()).findByText("bytes of notes.md")).toBeInTheDocument();
    for (const key of ["Download", "Expand", "Close"])
      expect(within(openPane()).getByRole("button", { name: key })).toBeInTheDocument();

    await user.click(within(notes).getByRole("button", { name: "Hide" }));
    expect(pane()).not.toBeInTheDocument();
    expect(within(notes).getByRole("button", { name: "Open preview" })).toBeInTheDocument();
  });

  it("the switcher lists what was opened in this chat; another file replaces the one shown", async () => {
    const { user } = await openAcme("Both:\n\nMEDIA:work/Acme proposal.pdf\nMEDIA:work/notes.md", [
      PROPOSAL,
      NOTES,
    ]);
    await openPreview(user, "notes.md");
    await openPreview(user, "Acme proposal.pdf");
    expect(paneShows()).toHaveAccessibleName("Showing Acme proposal.pdf");
    expect(
      within(card("notes.md")).getByRole("button", { name: "Open preview" }),
    ).toBeInTheDocument();
    expect(
      within(card("Acme proposal.pdf")).getByRole("button", { name: "Hide" }),
    ).toBeInTheDocument();

    await user.click(paneShows());
    const opened = screen.getByRole("menu");
    expect(
      within(opened)
        .getAllByRole("menuitem")
        .map((item) => item.textContent),
    ).toEqual([expect.stringContaining("notes.md"), expect.stringContaining("Acme proposal.pdf")]);
    await user.click(within(opened).getByRole("menuitem", { name: /notes\.md/ }));
    expect(paneShows()).toHaveAccessibleName("Showing notes.md");

    await user.click(within(openPane()).getByRole("button", { name: "Close" }));
    expect(pane()).not.toBeInTheDocument();
  });

  it("Expand gives the file the whole page, and pressing it again brings the chat back", async () => {
    const { user } = await openAcme("Here:\n\nMEDIA:work/notes.md", [NOTES]);
    await openPreview(user, "notes.md");

    await user.click(within(openPane()).getByRole("button", { name: "Expand" }));
    expect(screen.queryByRole("log", { name: "Messages" })).not.toBeInTheDocument();
    await user.click(within(openPane()).getByRole("button", { name: "Show the chat" }));
    expect(sessionLog()).toBeInTheDocument();
  });

  it("Expand belongs to the chat it was pressed in", async () => {
    const engine = new FakeEngine();
    for (const [session, file] of [
      ["acme", NOTES],
      [
        "globex",
        {
          ...NOTES,
          id: "globex-notes",
          session_id: "globex",
          name: "globex.md",
          source_path: "work/globex.md",
        },
      ],
    ] as const) {
      engine.publishedFiles.set(file.id, file);
      engine.publishedBytes.set(file.id, new TextEncoder().encode(`bytes of ${file.name}`));
      engine.seed(
        session,
        [
          ["rep", "Notes"],
          ["atlas", `Here:\n\nMEDIA:${file.source_path}`],
        ],
        session === "acme" ? "Acme" : "Globex",
      );
    }
    const { user } = await openMainWindow({ engine });
    await openFromRail("Acme");
    await openPreview(user, "notes.md");
    await user.click(within(openPane()).getByRole("button", { name: "Expand" }));

    await openFromRail("Globex");
    await openPreview(user, "globex.md");

    expect(within(openPane()).getByRole("button", { name: "Expand" })).toBeInTheDocument();
    expect(sessionLog()).toBeInTheDocument();
  });

  it("the rep drags the divider to make the pane wider or narrower, and it keeps that width", async () => {
    const { user } = await openAcme("Here:\n\nMEDIA:work/notes.md", [NOTES]);
    await openPreview(user, "notes.md");
    const divider = () => screen.getByRole("separator", { name: "Resize the side pane" });
    const width = () => Number(divider().getAttribute("aria-valuenow"));
    const start = width();

    fireEvent.pointerDown(divider(), { clientX: 1000, pointerId: 1 });
    fireEvent.pointerMove(divider(), { clientX: 900, pointerId: 1 });
    fireEvent.pointerUp(divider(), { clientX: 900, pointerId: 1 });
    expect(width()).toBe(start + 100);

    divider().focus();
    await user.keyboard("{ArrowRight}");
    expect(width()).toBe(start + 60);

    await user.click(within(openPane()).getByRole("button", { name: "Close" }));
    await openPreview(user, "notes.md");
    expect(width()).toBe(start + 60);
  });

  it("Download in the pane saves the original to Downloads", async () => {
    const { user, computer } = await openAcme("Here:\n\nMEDIA:work/notes.md", [NOTES]);
    await openPreview(user, "notes.md");

    await user.click(within(openPane()).getByRole("button", { name: "Download" }));

    await waitFor(() =>
      expect(computer.downloads).toEqual([
        { name: "notes.md", bytes: [...new TextEncoder().encode("bytes of notes.md")] },
      ]),
    );
  });
});

describe("a card's Download", () => {
  it("saves the original to Downloads without opening it", async () => {
    const { user, computer } = await openAcme("Here:\n\nMEDIA:work/notes.md", [NOTES]);

    await user.click(
      within(await knownCard("notes.md")).getByRole("button", { name: "Download notes.md" }),
    );

    await waitFor(() =>
      expect(computer.downloads).toEqual([
        { name: "notes.md", bytes: [...new TextEncoder().encode("bytes of notes.md")] },
      ]),
    );
    expect(statuses()).toContain("Saved to Downloads.");
    expect(pane()).not.toBeInTheDocument();
  });
});

describe("a Drive file's card", () => {
  const LINK = "https://docs.google.com/spreadsheets/d/sheet-1/edit";
  const IN_DRIVE: ArtifactView = {
    ...PIPELINE,
    drive_file: { provider: "google", account: "dana@acme.com", app: "Google Sheets", link: LINK },
  };

  it("opens the file in its app in the rep's browser, beside Open preview and Download", async () => {
    const { user, computer } = await openAcme("Here:\n\nMEDIA:work/pipeline.xlsx", [IN_DRIVE]);
    const shown = await knownCard("pipeline.xlsx");

    expect(within(shown).getByRole("button", { name: "Open preview" })).toBeInTheDocument();
    expect(
      within(shown).getByRole("button", { name: "Download pipeline.xlsx" }),
    ).toBeInTheDocument();
    expect(within(shown).queryByRole("button", { name: /Save to Drive/ })).not.toBeInTheDocument();
    await user.click(within(shown).getByRole("button", { name: "Open in Google Sheets" }));

    expect(computer.driveFilesOpened).toEqual([LINK]);
    expect(pane()).not.toBeInTheDocument();
  });

  it("opens a OneDrive file in Excel on the web", async () => {
    const onedrive = "https://contoso-my.sharepoint.com/personal/dana/_layouts/15/Doc.aspx?id=1";
    const inOneDrive: ArtifactView = {
      ...PIPELINE,
      drive_file: { provider: "microsoft", account: "dana@acme.com", app: "Excel", link: onedrive },
    };
    const { user, computer } = await openAcme("Here:\n\nMEDIA:work/pipeline.xlsx", [inOneDrive]);
    const shown = await knownCard("pipeline.xlsx");

    expect(within(shown).queryByRole("button", { name: /Save to Drive/ })).not.toBeInTheDocument();
    await user.click(within(shown).getByRole("button", { name: "Open in Excel" }));

    expect(computer.driveFilesOpened).toEqual([onedrive]);
  });

  const SHEETS = [{ name: "Deals", rows: [["Acme", "120"]], truncated: false }];

  it("a preview of the version Atlas made, its Drive unreachable, says it may be out of date", async () => {
    const { user, engine } = await openAcme("Here:\n\nMEDIA:work/pipeline.xlsx", [IN_DRIVE]);
    engine.publishedSheets.set("pipeline", SHEETS);
    engine.cloud.driveStates.set("pipeline", "stale");

    await openPreview(user, "pipeline.xlsx");

    expect(
      await within(openPane()).findByText("This is the version Atlas made. It may be out of date."),
    ).toBeInTheDocument();
    expect(within(openPane()).getByRole("table", { name: "Deals" })).toBeInTheDocument();
    const shown = await knownCard("pipeline.xlsx");
    expect(
      within(shown).getByRole("button", { name: "Open in Google Sheets" }),
    ).toBeInTheDocument();
  });

  it("a file the rep removed from their Drive previews Atlas's version, and its card stops opening it", async () => {
    const { user, engine } = await openAcme("Here:\n\nMEDIA:work/pipeline.xlsx", [IN_DRIVE]);
    engine.publishedSheets.set("pipeline", SHEETS);
    engine.cloud.driveStates.set("pipeline", "removed");
    // The engine records what the read found, so the file's card reads it next.
    engine.publishedFiles.set("pipeline", { ...IN_DRIVE, drive_problem: "removed" });

    await openPreview(user, "pipeline.xlsx");

    expect(
      await within(openPane()).findByText(
        "This is the version Atlas made. The file was removed from your Drive.",
      ),
    ).toBeInTheDocument();
    const shown = await knownCard("pipeline.xlsx");
    await waitFor(() =>
      expect(within(shown).getByText("Removed from your Drive")).toBeInTheDocument(),
    );
    expect(
      within(shown).queryByRole("button", { name: "Open in Google Sheets" }),
    ).not.toBeInTheDocument();
    expect(
      within(shown).getByRole("button", { name: "Download pipeline.xlsx" }),
    ).toBeInTheDocument();
  });

  it("a OneDrive file's preview says when it is the version Atlas made", async () => {
    const inOneDrive: ArtifactView = {
      ...PIPELINE,
      drive_file: { provider: "microsoft", account: "dana@acme.com", app: "Excel", link: "x" },
    };
    const { user, engine } = await openAcme("Here:\n\nMEDIA:work/pipeline.xlsx", [inOneDrive]);
    engine.publishedSheets.set("pipeline", SHEETS);
    engine.cloud.driveStates.set("pipeline", "removed");

    await openPreview(user, "pipeline.xlsx");

    expect(
      await within(openPane()).findByText(
        "This is the version Atlas made. The file was removed from your OneDrive.",
      ),
    ).toBeInTheDocument();
  });

  it("a OneDrive file the rep deleted says it was removed from their OneDrive", async () => {
    const removed: ArtifactView = {
      ...PIPELINE,
      drive_file: { provider: "microsoft", account: "dana@acme.com", app: "Excel", link: "x" },
      drive_problem: "removed",
    };
    await openAcme("Here:\n\nMEDIA:work/pipeline.xlsx", [removed]);
    const shown = await knownCard("pipeline.xlsx");

    expect(within(shown).getByText("Removed from your OneDrive")).toBeInTheDocument();
    expect(within(shown).queryByRole("button", { name: "Open in Excel" })).not.toBeInTheDocument();
  });

  it("any other file's card keeps today's keys", async () => {
    await openAcme("Here:\n\nMEDIA:work/pipeline.xlsx", [PIPELINE]);
    const shown = await knownCard("pipeline.xlsx");

    expect(
      within(shown)
        .getAllByRole("button")
        .map((key) => key.textContent || key.title),
    ).toEqual(["Open preview", "Download pipeline.xlsx"]);
  });
});

describe("the preview pane's keys", () => {
  // 2026-11-04: the developer kept the pane to reading and downloading; Share and Save to Drive
  // stay on the Documents page.
  it("offer Download, and neither Share nor Save to Drive", async () => {
    const { user } = await openAcme("Here:\n\nMEDIA:work/notes.md", [NOTES]);
    await openPreview(user, "notes.md");

    expect(within(openPane()).getByRole("button", { name: "Download" })).toBeInTheDocument();
    expect(within(openPane()).queryByRole("button", { name: "Save to Drive" })).toBeNull();
    expect(within(openPane()).queryByRole("button", { name: /^Share/ })).toBeNull();
  });

  it("leave the file's card plain while its preview is open", async () => {
    const { user } = await openAcme("Here:\n\nMEDIA:work/notes.md", [NOTES]);
    await openPreview(user, "notes.md");

    expect(card("notes.md").className).not.toContain("grow-line");
  });
});

describe("previews in the side pane", () => {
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

    // Main keeps only its newest pages, so a page shown again asks for an address of its own
    // rather than reusing one main may have let go ("Not found").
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
    // Shiki loads on first use (seconds under load), then paints GitHub Light Default's keyword red.
    const keyword = await within(lines).findByText("import", {}, { timeout: 10_000 });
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
  /** A new session whose run publishes `file` and names it as it ends. */
  async function answerWithFile(engine: FakeEngine, run: FakeRun, file: ArtifactView) {
    engine.publishedFiles.set(file.id, { ...file, session_id: run.sessionId });
    engine.publishedBytes.set(file.id, new TextEncoder().encode(`bytes of ${file.name}`));
    await engineDoes(() => run.delta(`Done.\n\nMEDIA:${file.source_path}\n`));
    await engineDoes(() => run.complete());
  }

  it("when an answer finishes, its newest file opens into the empty pane", async () => {
    const engine = new FakeEngine();
    const { user, messageBox } = await openSessionPage(engine);
    await user.type(messageBox(), "Make the Acme proposal{Enter}");

    await answerWithFile(engine, await engine.nextRun(), PROPOSAL);

    await waitFor(() => expect(paneShows()).toHaveAccessibleName("Showing Acme proposal.pdf"));
  });

  it("a picture an answer made shows small in it, and never opens the pane by itself", async () => {
    const engine = new FakeEngine();
    const { user, messageBox } = await openSessionPage(engine);
    await user.type(messageBox(), "Make me an icon of a rocket{Enter}");

    await answerWithFile(engine, await engine.nextRun(), ROCKET);

    await user.click(await within(sessionLog()).findByRole("button", { name: "Open rocket.png" }));
    expect(await screen.findByRole("dialog", { name: "rocket.png" })).toBeInTheDocument();
    expect(pane()).not.toBeInTheDocument();
  });

  it("an answer that made a picture and a document offers the pane the document", async () => {
    const engine = new FakeEngine();
    const { user, messageBox } = await openSessionPage(engine);
    await user.type(messageBox(), "Make the proposal and its cover picture{Enter}");
    const run = await engine.nextRun();
    for (const file of [PROPOSAL, ROCKET]) {
      engine.publishedFiles.set(file.id, { ...file, session_id: run.sessionId });
      engine.publishedBytes.set(file.id, new TextEncoder().encode(`bytes of ${file.name}`));
    }
    // The picture is named last, so it is the answer's newest file.
    await engineDoes(() =>
      run.delta("Done.\n\nMEDIA:work/Acme proposal.pdf\nMEDIA:work/rocket.png\n"),
    );
    await engineDoes(() => run.complete());

    await waitFor(() => expect(paneShows()).toHaveAccessibleName("Showing Acme proposal.pdf"));
  });

  it("a file a live answer made without naming it gets a card at its end, and opens", async () => {
    const engine = new FakeEngine();
    const { user, messageBox } = await openSessionPage(engine);
    await user.type(messageBox(), "Write up the notes{Enter}");
    const run = await engine.nextRun();
    // Published during the run: its reply id is the engine's, which the live reply doesn't know.
    engine.publishedFiles.set(NOTES.id, { ...NOTES, session_id: run.sessionId, reply_id: 7 });
    engine.publishedBytes.set(NOTES.id, new TextEncoder().encode("bytes of notes.md"));

    await engineDoes(() => run.delta("The notes are written."));
    await engineDoes(() => run.complete());

    await knownCard("notes.md");
    await waitFor(() => expect(paneShows()).toHaveAccessibleName("Showing notes.md"));
  });

  it("each live answer keeps the cards of the files it made without naming them", async () => {
    const engine = new FakeEngine();
    const { user, messageBox } = await openSessionPage(engine);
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

  it("once the rep closed the pane in a session, a finished answer leaves it closed", async () => {
    const engine = new FakeEngine();
    const { user, messageBox } = await openSessionPage(engine);
    await user.type(messageBox(), "Make the Acme proposal{Enter}");
    await answerWithFile(engine, await engine.nextRun(), PROPOSAL);
    await waitFor(() => expect(pane()).toBeInTheDocument());
    await user.click(within(openPane()).getByRole("button", { name: "Close" }));

    await user.type(messageBox(), "And the notes{Enter}");
    await answerWithFile(engine, await engine.nextRun(), NOTES);

    await knownCard("notes.md");
    expect(pane()).not.toBeInTheDocument();
  });

  it("a file the rep is reading isn't replaced by a newer answer's", async () => {
    const engine = new FakeEngine();
    const { user, messageBox } = await openSessionPage(engine);
    await user.type(messageBox(), "Make the Acme proposal{Enter}");
    await answerWithFile(engine, await engine.nextRun(), PROPOSAL);
    await waitFor(() => expect(pane()).toBeInTheDocument());

    await user.type(messageBox(), "And the notes{Enter}");
    await answerWithFile(engine, await engine.nextRun(), NOTES);

    await knownCard("notes.md");
    expect(paneShows()).toHaveAccessibleName("Showing Acme proposal.pdf");
  });
});
