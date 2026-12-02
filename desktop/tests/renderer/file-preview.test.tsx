// A file Atlas made, opened beside the Trail's list (old Atlas views/atlas/TrailPaper.tsx
// `FileView`, PdfFilePreview.tsx and OfficeFilePreview.tsx): what it is and who it was for, its
// preview (a PDF's pages, an Office file's PDF once Atlas prepared one, a text file's words), and
// Download and Save to Drive. Drawing PDF pages needs a real browser; these tests stop where the
// PDF arrives.
import { screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { OpenFile } from "../../src/renderer/api/files";
import type { AtlasSources } from "../../src/renderer/api/sources";
import { FakeDocuments, type FakeDocument } from "./fake-documents";
import { FakeComputer } from "./fake-grants";
import { FakeTrail } from "./fake-trail";
import { openMainWindow, searchTo, statuses } from "./open-main-window";

const NOW = new Date(2026, 9, 9, 9, 30);

const REPORT: FakeDocument = {
  id: "check",
  kind: "routine",
  title: "Pipeline check",
  hoursAgo: 2,
  sections: [
    { key: "report", label: "The report", md: "Four deals with no next step." },
    {
      key: "files",
      label: "Its files",
      files: [
        { id: "f-pdf", name: "pipeline-check.pdf" },
        { id: "f-xlsx", name: "pipeline.xlsx" },
        { id: "f-md", name: "notes.md" },
        { id: "f-rocket", name: "rocket.png" },
        { id: "f-moon", name: "moon.png" },
      ],
    },
  ],
};

const FILES: Record<string, OpenFile> = {
  "f-pdf": {
    id: "f-pdf",
    name: "pipeline-check.pdf",
    kind: "pdf",
    at: new Date(2026, 9, 9, 7, 30).toISOString(),
    bytes: 48_000,
    madeBy: { routine: "Pipeline check" },
  },
  "f-xlsx": {
    id: "f-xlsx",
    name: "pipeline.xlsx",
    kind: "office",
    at: new Date(2026, 9, 9, 7, 30).toISOString(),
    madeBy: { routine: "Pipeline check" },
  },
  "f-md": {
    id: "f-md",
    name: "notes.md",
    kind: "markdown",
    at: new Date(2026, 9, 8, 16, 10).toISOString(),
    madeBy: { askSession: "session-acme" },
  },
  "f-rocket": {
    id: "f-rocket",
    name: "rocket.png",
    kind: "image",
    mediaType: "image/png",
    at: new Date(2026, 9, 9, 7, 30).toISOString(),
    madeBy: { routine: "Pipeline check" },
  },
  "f-moon": {
    id: "f-moon",
    name: "moon.png",
    kind: "image",
    mediaType: "image/png",
    at: new Date(2026, 9, 9, 7, 30).toISOString(),
    madeBy: { routine: "Pipeline check" },
  },
};

const never = () => new Promise<never>(() => undefined);

function files(more: Partial<AtlasSources> = {}): Partial<AtlasSources> {
  return {
    ...new FakeDocuments([REPORT], NOW).sources,
    file: async (id) => FILES[id] ?? null,
    filePdf: never,
    fileText: async () => ({ text: "# Notes\n\nCall **Priya** first.", truncated: false }),
    fileBytes: async () => new Uint8Array([1, 2, 3]),
    fileDownload: async () => ({ bytes: new Uint8Array([1, 2, 3]) }),
    ...more,
  };
}

/** Opens Pipeline check from Home and presses the file named `name` among its files. */
async function openFile(name: string, sources: Partial<AtlasSources>, computer?: FakeComputer) {
  const page = await openMainWindow({ sources, computer });
  await page.user.click(
    within(await screen.findByRole("region", { name: "Today" })).getByRole("button", {
      name: /^Pipeline check, /,
    }),
  );
  const report = await screen.findByRole("article", { name: "Pipeline check" });
  await page.user.click(within(report).getByRole("button", { name }));
  return page;
}

const paper = (name: string) => screen.findByRole("article", { name });

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(NOW);
});
afterEach(() => vi.useRealTimers());

describe("a file Atlas made", () => {
  it("opens beside the Trail's list, says what it is and who it was for, and Back returns", async () => {
    const filePdf = vi
      .fn<AtlasSources["filePdf"]>()
      .mockRejectedValueOnce(new Error("damaged"))
      .mockImplementation(never);
    const { user } = await openFile("pipeline-check.pdf", files({ filePdf }));
    const pdf = await paper("pipeline-check.pdf");

    // The file is named by its own page, and to a reader. The list beside it is the page's h1
    // (What Atlas did), so no crumb points at it (R108).
    const crumbs = screen.getByRole("navigation", { name: "Breadcrumb" });
    expect(within(crumbs).queryByRole("button", { name: "What Atlas did" })).toBeNull();
    expect(within(crumbs).getByText("pipeline-check.pdf")).toHaveAttribute("aria-current", "page");
    expect(screen.getByRole("region", { name: /^What Atlas did: / })).toBeInTheDocument();
    expect(pdf).toHaveTextContent("PDF · from Pipeline check");
    expect(pdf).toHaveTextContent("Today 7:30 am · 47 KB");
    expect(await within(pdf).findByRole("alert")).toHaveTextContent(
      "Could not render this PDF. It may be damaged, protected or too large.",
    );
    await user.click(within(pdf).getByRole("button", { name: "Retry preview" }));
    expect(await within(pdf).findByRole("status", { name: "Preview" })).toHaveTextContent(
      "Opening the preview",
    );
    expect(filePdf).toHaveBeenCalledTimes(2);

    await user.click(screen.getByRole("button", { name: "Back" }));
    expect(await paper("Pipeline check")).toBeInTheDocument();
  });

  it("an Office file says Atlas is preparing its preview", async () => {
    await openFile("pipeline.xlsx", files());
    expect(
      await within(await paper("pipeline.xlsx")).findByRole("status", { name: "Preview" }),
    ).toHaveTextContent("Preparing the preview");
  });

  it("a text file shows its words, and one made for an ask opens that ask", async () => {
    await openFile("notes.md", files());
    const notes = await paper("notes.md");
    expect(notes).toHaveTextContent("Text · from your chat");
    expect(await within(notes).findByText("Priya")).toBeInTheDocument();
    expect(within(notes).getByRole("button", { name: "Open the chat" })).toBeEnabled();
  });

  it("Download saves it to Downloads", async () => {
    const computer = new FakeComputer();
    computer.allowAll();
    const { user } = await openFile("pipeline-check.pdf", files(), computer);
    const pdf = await paper("pipeline-check.pdf");

    await user.click(within(pdf).getByRole("button", { name: "Download" }));

    await waitFor(() => expect(statuses()).toContain("Saved to Downloads."));
    expect(computer.downloads).toEqual([{ name: "pipeline-check.pdf", bytes: [1, 2, 3] }]);
    expect(within(pdf).getByRole("button", { name: "In Downloads" })).toBeInTheDocument();
  });

  it("Save to Drive puts it in the rep's Drive, then opens it there", async () => {
    const { user } = await openFile(
      "pipeline-check.pdf",
      files({
        saveFileToDrive: async () => ({ provider: "google", url: "https://drive.example/f" }),
      }),
    );
    const pdf = await paper("pipeline-check.pdf");

    await user.click(within(pdf).getByRole("button", { name: "Save to Drive" }));

    await waitFor(() => expect(statuses()).toContain("Saved to your Drive."));
    expect(within(pdf).getByRole("button", { name: "Open in Google" })).toBeInTheDocument();
    expect(pdf).toHaveTextContent("In your Drive");
  });

  it("with no Drive connected, Save to Drive says so", async () => {
    const { user } = await openFile(
      "pipeline-check.pdf",
      files({
        saveFileToDrive: async () => {
          throw new Error("no_drive");
        },
      }),
    );

    await user.click(
      within(await paper("pipeline-check.pdf")).getByRole("button", { name: "Save to Drive" }),
    );

    await waitFor(() =>
      expect(statuses()).toContain(
        "No Drive or OneDrive is connected, so this file stays with Atlas. Connect one in Connectors.",
      ),
    );
  });

  it("opens from its row on the Trail, keeping Find; Close goes back to its row", async () => {
    const trail = new FakeTrail(
      [
        {
          id: "f:f-pdf",
          kind: "made",
          text: "pipeline-check.pdf",
          detail: "PDF · from Pipeline check",
          from: "file",
          link: { to: "file", id: "f-pdf" },
          hoursAgo: 2,
        },
      ],
      NOW,
    );
    const { user } = await openMainWindow({ sources: { ...files(), ...trail.sources } });
    await searchTo(user, "What Atlas did");
    await user.type(
      await screen.findByRole("textbox", { name: "Find in What Atlas did" }),
      "pipeline",
    );
    await user.click(screen.getByRole("button", { name: /^pipeline-check\.pdf/ }));
    const pdf = await paper("pipeline-check.pdf");
    expect(screen.getByRole("textbox", { name: "Find in What Atlas did" })).toHaveValue("pipeline");
    expect(screen.getByRole("button", { name: /^pipeline-check\.pdf/ })).toHaveAttribute(
      "aria-current",
      "true",
    );

    await user.click(within(pdf).getByRole("button", { name: "Close" }));
    expect(screen.queryByRole("article")).toBeNull();
    expect(screen.getByRole("textbox", { name: "Find in What Atlas did" })).toHaveValue("pipeline");
    expect(screen.getByRole("button", { name: /^pipeline-check\.pdf/ })).toHaveFocus();
  });

  it("a picture among a document's files opens large over it, with ‹ › to its other pictures", async () => {
    const { user } = await openFile("rocket.png", files());

    const viewer = await screen.findByRole("dialog", { name: "rocket.png" });
    expect(within(viewer).getByRole("figure", { name: "rocket.png" })).toBeInTheDocument();
    expect(viewer).toHaveTextContent("1 of 2");
    await user.click(within(viewer).getByRole("button", { name: "Next picture" }));
    expect(await screen.findByRole("dialog", { name: "moon.png" })).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Close picture" }));
    expect(screen.queryByRole("dialog")).toBeNull();
    // The document stays where it was: the picture never left it for What Atlas did.
    expect(await paper("Pipeline check")).toBeInTheDocument();
    expect(screen.queryByRole("heading", { level: 1, name: "What Atlas did" })).toBeNull();
  });

  it("a picture opens from its row on the Trail large in the middle of the window", async () => {
    const trail = new FakeTrail(
      [
        {
          id: "f:f-rocket",
          kind: "made",
          text: "rocket.png",
          detail: "Picture · from Pipeline check",
          from: "file",
          link: { to: "file", id: "f-rocket" },
          hoursAgo: 2,
        },
      ],
      NOW,
    );
    const { user } = await openMainWindow({ sources: { ...files(), ...trail.sources } });
    await searchTo(user, "What Atlas did");
    await user.click(await screen.findByRole("button", { name: /^rocket\.png/ }));

    const viewer = await screen.findByRole("dialog", { name: "rocket.png" });
    expect(within(viewer).getByRole("button", { name: "Download" })).toBeInTheDocument();
    // Never beside the list, as a document opens.
    expect(screen.queryByRole("article", { name: "rocket.png" })).toBeNull();

    await user.click(within(viewer).getByRole("button", { name: "Close picture" }));
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(screen.getByRole("button", { name: /^rocket\.png/ })).toHaveFocus();
  });

  it("a file no longer kept says so", async () => {
    await openFile("pipeline.xlsx", files({ file: async () => null }));

    expect(
      await screen.findByRole("heading", { name: "This file isn't in What Atlas did any more" }),
    ).toBeInTheDocument();
  });
});
