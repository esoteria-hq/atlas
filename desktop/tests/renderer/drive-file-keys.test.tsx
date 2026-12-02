// A Drive file's keys wherever the desktop shows a file's keys: the side pane, What Atlas did and a
// Documents document offer Open in {app} and Download, never Save to Drive; any other published file
// keeps Save to Drive. Download saves a Drive file as the Office file it is now, under that file's
// name, and says once when it is the version Atlas made instead.
import { screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { ArtifactView } from "../../src/contract/generated";
import { FakeEngine } from "./fake-engine";
import { openMainWindow, searchTo, statuses } from "./open-main-window";
import { openFromRail, sessionLog } from "./open-session";
import { dayKeyOf } from "../../src/renderer/lib/time";

const LINK = "https://docs.google.com/spreadsheets/d/sheet-1/edit";
const PROPOSAL: ArtifactView = {
  id: "proposal",
  task_id: "task-acme",
  session_id: "acme",
  reply_id: 2,
  name: "Acme proposal.pdf",
  kind: "pdf",
  media_type: "application/pdf",
  size: "bytes of Acme proposal.pdf".length,
  digest: "d-proposal",
  created_at: 1791696600,
  source_path: "work/Acme proposal.pdf",
};
const PIPELINE: ArtifactView = {
  ...PROPOSAL,
  id: "pipeline",
  name: "pipeline.xlsx",
  kind: "office",
  media_type: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
  size: "bytes of pipeline.xlsx".length,
  digest: "d-pipeline",
  source_path: "work/pipeline.xlsx",
  drive_file: { provider: "google", account: "dana@acme.com", app: "Google Sheets", link: LINK },
};

function engineWith(...files: ArtifactView[]) {
  const engine = new FakeEngine();
  for (const file of files) {
    engine.publishedFiles.set(file.id, file);
    engine.publishedBytes.set(file.id, new TextEncoder().encode(`bytes of ${file.name}`));
  }
  return engine;
}

/** The Acme chat, its answer naming `files`, with `name`'s preview open in the side pane. */
async function inThePane(name: string, ...files: ArtifactView[]) {
  const engine = engineWith(...files);
  const media = files.map((file) => `MEDIA:${file.source_path}`).join("\n");
  engine.seed(
    "acme",
    [
      ["rep", "Make the Acme files"],
      ["atlas", `Here:\n\n${media}`],
    ],
    "Acme",
  );
  const page = await openMainWindow({ engine });
  await openFromRail("Acme");
  const shown = await waitFor(() => {
    const card = within(sessionLog()).getByRole("group", { name });
    return within(card).getByRole("button", { name: "Open preview" });
  });
  await page.user.click(shown);
  return { ...page, engine, pane: screen.getByRole("complementary", { name: "Preview" }) };
}

/** `file` open in What Atlas did. */
async function inTheTrail(file: ArtifactView, engine = engineWith(file)) {
  const page = await openMainWindow({ engine });
  await searchTo(page.user, "What Atlas did");
  await page.user.click(await screen.findByRole("button", { name: new RegExp(file.name) }));
  return { ...page, engine, shown: await screen.findByRole("article", { name: file.name }) };
}

const keysOf = (where: HTMLElement) =>
  within(where)
    .getAllByRole("button")
    .map((key) => key.textContent || key.getAttribute("aria-label"));

describe("the side pane's keys", () => {
  it("a Drive file opens in its app in the rep's browser, with Download and no Save to Drive", async () => {
    const { user, computer, pane } = await inThePane("pipeline.xlsx", PIPELINE);

    expect(within(pane).getByRole("button", { name: "Download" })).toBeInTheDocument();
    expect(within(pane).queryByRole("button", { name: "Save to Drive" })).not.toBeInTheDocument();
    await user.click(within(pane).getByRole("button", { name: "Open in Google Sheets" }));

    expect(computer.driveFilesOpened).toEqual([LINK]);
  });

  it("a PDF that isn't a Drive file has Download and no Drive key", async () => {
    const { pane } = await inThePane("Acme proposal.pdf", PROPOSAL, PIPELINE);

    expect(within(pane).getByRole("button", { name: "Download" })).toBeInTheDocument();
    expect(within(pane).queryByRole("button", { name: "Save to Drive" })).not.toBeInTheDocument();
    expect(within(pane).queryByRole("button", { name: /^Open in/ })).not.toBeInTheDocument();
  });

  it("a Drive file the rep removed from their Drive says so instead of opening it", async () => {
    const removed: ArtifactView = { ...PIPELINE, drive_problem: "removed" };
    const { pane } = await inThePane("pipeline.xlsx", removed);

    expect(await within(pane).findByText("Removed from your Drive")).toBeInTheDocument();
    expect(within(pane).queryByRole("button", { name: /^Open in/ })).not.toBeInTheDocument();
    expect(within(pane).queryByRole("button", { name: "Save to Drive" })).not.toBeInTheDocument();
  });
});

describe("What Atlas did's keys", () => {
  it("a Drive file opens in its app, with Download and no Save to Drive", async () => {
    const { user, computer, shown } = await inTheTrail(PIPELINE);

    const keys = keysOf(shown);
    expect(keys).toContain("Download");
    expect(keys).not.toContain("Save to Drive");
    await user.click(within(shown).getByRole("button", { name: "Open in Google Sheets" }));

    expect(computer.driveFilesOpened).toEqual([LINK]);
  });

  it("a PDF keeps Save to Drive", async () => {
    const { shown } = await inTheTrail(PROPOSAL);

    expect(within(shown).getByRole("button", { name: "Save to Drive" })).toBeInTheDocument();
    expect(within(shown).queryByRole("button", { name: /^Open in/ })).not.toBeInTheDocument();
  });

  it("Download saves a Google file as the Office file it is now, under that file's name", async () => {
    const legacy: ArtifactView = { ...PIPELINE, name: "territory.xls" };
    const engine = engineWith(legacy);
    engine.cloud.downloadNames.set("pipeline", "territory.xlsx");
    const { user, computer, shown } = await inTheTrail(legacy, engine);

    await user.click(within(shown).getByRole("button", { name: "Download" }));

    await waitFor(() =>
      expect(computer.downloads).toEqual([
        { name: "territory.xlsx", bytes: [...new TextEncoder().encode("bytes of territory.xls")] },
      ]),
    );
    expect(statuses()).toContain("Saved to Downloads.");
  });

  it("a download of the version Atlas made, its Drive unreachable, says so once", async () => {
    const engine = engineWith(PIPELINE);
    engine.cloud.driveStates.set("pipeline", "stale");
    const { user, computer, shown } = await inTheTrail(PIPELINE, engine);

    await user.click(within(shown).getByRole("button", { name: "Download" }));

    await waitFor(() => expect(computer.downloads).toHaveLength(1));
    expect(statuses().filter((said) => said?.includes("Saved to Downloads"))).toEqual([
      "Saved to Downloads. It's the version Atlas made, which may be out of date.",
    ]);
  });
});

describe("a Documents document's keys", () => {
  it("a Drive file in Documents opens in its app, with Download and no Save to Drive", async () => {
    const engine = engineWith(PIPELINE);
    const made = Date.now() / 1000;
    engine.documents.set(PIPELINE.id, {
      id: PIPELINE.id,
      kind: "document",
      title: PIPELINE.name,
      for_date: dayKeyOf(new Date()),
      created_at: made,
      task_id: PIPELINE.task_id,
      body: "",
      made_in: "Acme",
      read_at: made,
      file_id: PIPELINE.id,
    });
    const { user, computer } = await openMainWindow({ engine, served: { meetings: "engine" } });
    await searchTo(user, "Documents");
    const today = await screen.findByRole("region", { name: "Today" });
    await user.click(within(today).getByRole("button", { name: /pipeline\.xlsx/ }));

    const open = await screen.findByRole("button", { name: "Open in Google Sheets" });
    expect(screen.getByRole("button", { name: /Download/ })).toBeVisible();
    expect(screen.queryByRole("button", { name: "Save to Drive" })).toBeNull();
    await user.click(open);
    expect(computer.driveFilesOpened).toEqual([LINK]);
  });
});
