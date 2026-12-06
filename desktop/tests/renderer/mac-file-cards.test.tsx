// Mac file cards: a file on the rep's Mac that Atlas names on a MEDIA: line is a card in its reply
// with Open preview (beside the chat, for what the pane can draw), Open (in its own app) and Show in
// Finder, carried out on this Mac; a file that isn't on this computer says so
// (.scratch/mac-files/issues/03-mac-file-cards-open-and-show-in-finder.md).
import { screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { FakeEngine } from "./fake-engine";
import { FakeComputer } from "./fake-grants";
import { openMainWindow } from "./open-main-window";
import { openFromRail, sessionLog } from "./open-session";

const DECK = "~/Work/Clients/Acme deck.pptx";

async function openAcme(answer: string, platform?: string) {
  const engine = new FakeEngine();
  engine.seed(
    "acme",
    [
      ["rep", "Find the Acme deck on my Mac"],
      ["atlas", answer],
    ],
    "Acme",
  );
  const page = await openMainWindow({ engine, platform });
  return { ...page, open: () => openFromRail("Acme") };
}

async function loadedCard(name: string, ready: (card: HTMLElement) => void) {
  return waitFor(() => {
    const card = within(sessionLog()).getByRole("group", { name });
    ready(card);
    return card;
  });
}

describe("a Mac file card", () => {
  it("shows the file Atlas named, and opens it in its app or in Finder on this Mac", async () => {
    const { user, computer, open } = await openAcme(`Here it is.\n\nMEDIA:${DECK}`);
    computer.macFiles.set(DECK, {
      path: DECK,
      name: "Acme deck.pptx",
      folder: "~/Work/Clients",
      kind: "presentation",
      size: 4_200_000,
    });
    await open();

    const card = await loadedCard("Acme deck.pptx", (current) =>
      expect(current).toHaveTextContent("~/Work/Clients"),
    );
    await user.click(within(card).getByRole("button", { name: "Open" }));
    await user.click(within(card).getByRole("button", { name: "Show in Finder" }));

    expect(computer.macFilesOpened).toEqual([
      [DECK, "app"],
      [DECK, "finder"],
    ]);
    expect(within(sessionLog()).queryByText(`MEDIA:${DECK}`)).toBeNull();
  });

  it("previews a file the pane can draw beside the chat, read from this Mac", async () => {
    const NOTES = "~/Documents/Acme call notes.md";
    const { user, computer, open } = await openAcme(`Here they are.\n\nMEDIA:${NOTES}`);
    computer.macFiles.set(NOTES, {
      path: NOTES,
      name: "Acme call notes.md",
      folder: "~/Documents",
      kind: "text",
      size: 32,
    });
    computer.macFileBytes.set(NOTES, new TextEncoder().encode("# Acme\n\nPriya wants a pilot."));
    await open();

    const card = await loadedCard("Acme call notes.md", (current) =>
      within(current).getByRole("button", { name: "Open preview" }),
    );
    await user.click(within(card).getByRole("button", { name: "Open preview" }));
    const pane = await screen.findByRole("complementary", { name: "Preview" });
    expect(
      within(pane).getByRole("button", { name: "Showing Acme call notes.md" }),
    ).toBeInTheDocument();
    expect(await within(pane).findByText("Priya wants a pilot.")).toBeInTheDocument();
    // It stays on the Mac: the pane opens it there, never downloads it.
    expect(within(pane).queryByRole("button", { name: "Download" })).toBeNull();
    await user.click(within(pane).getByRole("button", { name: "Show in Finder" }));
    expect(computer.macFilesOpened).toEqual([[NOTES, "finder"]]);
  });

  it("opens a picture on this Mac large in the middle of the window", async () => {
    const SHOT = "~/Desktop/Acme pipeline.png";
    const { user, computer, open } = await openAcme(`Here it is.\n\nMEDIA:${SHOT}`);
    computer.macFiles.set(SHOT, {
      path: SHOT,
      name: "Acme pipeline.png",
      folder: "~/Desktop",
      kind: "image",
      size: 4,
    });
    computer.macFileBytes.set(SHOT, new Uint8Array([137, 80, 78, 71]));
    await open();

    const card = await loadedCard("Acme pipeline.png", (current) =>
      within(current).getByRole("button", { name: "View" }),
    );
    await user.click(within(card).getByRole("button", { name: "View" }));
    expect(await screen.findByRole("dialog", { name: "Acme pipeline.png" })).toBeInTheDocument();
    expect(screen.queryByRole("complementary", { name: "Preview" })).toBeNull();
  });

  it("offers no preview for a file the pane can't draw, which opens in its own app", async () => {
    const { computer, open } = await openAcme(`Here it is.\n\nMEDIA:${DECK}`);
    computer.macFiles.set(DECK, {
      path: DECK,
      name: "Acme deck.pptx",
      folder: "~/Work/Clients",
      kind: "presentation",
      size: 4_200_000,
    });
    await open();

    const card = await loadedCard("Acme deck.pptx", (current) =>
      within(current).getByRole("button", { name: "Open" }),
    );
    expect(within(card).queryByRole("button", { name: "Open preview" })).toBeNull();
  });

  it("draws a folder as a folder, and a file as a file", async () => {
    const CLIENTS = "~/Work/Clients";
    const { computer, open } = await openAcme(`Here.\n\nMEDIA:${CLIENTS}\n\nMEDIA:${DECK}`);
    computer.macFiles.set(CLIENTS, {
      path: CLIENTS,
      name: "Clients",
      folder: "~/Work",
      kind: "folder",
      size: 0,
    });
    computer.macFiles.set(DECK, {
      path: DECK,
      name: "Acme deck.pptx",
      folder: "~/Work/Clients",
      kind: "presentation",
      size: 4_200_000,
    });
    await open();

    await loadedCard("Clients", (current) =>
      expect(current.querySelector("[data-icon=folder]")).not.toBeNull(),
    );
    const file = await loadedCard("Acme deck.pptx", (current) =>
      expect(current).toHaveTextContent("~/Work/Clients"),
    );
    expect(file.querySelector("[data-icon=file]")).not.toBeNull();
  });

  it("shows a coding job's file by its place in the job's repository, never the job's folder", async () => {
    // The round 3 verify's tiles read the job's folder, which means nothing to the user (run
    // 2026-11-12-21-41-51-87752, case 6):
    // "~/Atlas/coding-jobs/job-7f9fb8faf90b…/rep…" (allow-word: rep, the tile cut "repo" short)
    const repository = "~/Atlas/coding-jobs/job-7f9fb8faf90b80982ef1f490/repo";
    const SHOT = `${repository}/screenshots/desktop.png`;
    const README = `${repository}/README.md`;
    const { computer, open } = await openAcme(`Here.\n\nMEDIA:${SHOT}\n\nMEDIA:${README}`);
    computer.macFiles.set(SHOT, {
      path: SHOT,
      name: "desktop.png",
      folder: `${repository}/screenshots`,
      kind: "image",
      size: 227_721,
    });
    computer.macFiles.set(README, {
      path: README,
      name: "README.md",
      folder: repository,
      kind: "text",
      size: 2_048,
    });
    await open();

    const shot = await loadedCard("desktop.png", (current) =>
      expect(current).toHaveTextContent("screenshots · 222 KB"),
    );
    const readme = await loadedCard("README.md", (current) =>
      expect(current).toHaveTextContent("2 KB"),
    );
    for (const card of [shot, readme]) {
      expect(card).not.toHaveTextContent("coding-jobs");
      expect(card).not.toHaveTextContent("job-7f9f");
      expect(card).not.toHaveTextContent("repo");
    }
  });

  it("on a PC, looks for the file on this PC, never on this Mac", async () => {
    const engine = new FakeEngine();
    engine.seed("acme", [["atlas", `Here it is.\n\nMEDIA:${DECK}`]], "Acme");
    const computer = new FakeComputer();
    computer.allowAll();
    await openMainWindow({
      engine,
      computer,
      platform: "win32",
      bridge: { mac: { ...computer.bridge.mac, file: () => new Promise(() => undefined) } },
    });
    await openFromRail("Acme");

    await loadedCard("Acme deck.pptx", (card) =>
      expect(card).toHaveTextContent("Looking on this PC"),
    );
  });

  it("says a file that isn't on this computer is on the Mac Atlas found it on", async () => {
    const { open } = await openAcme(`Here it is.\n\nMEDIA:${DECK}`);
    await open();

    const card = await loadedCard("Acme deck.pptx", (current) =>
      expect(current).toHaveTextContent("Not on this computer"),
    );
    expect(within(card).queryByRole("button", { name: "Open" })).toBeNull();
  });

  it("on Linux, shows a coding job's picture and names no Mac or Finder", async () => {
    // A Linux job's screenshot read "Not on this computer: it's on the Mac Atlas found it on"
    // (run 2026-12-06-06-54-19-4102965).
    const SHOT =
      "~/Atlas/coding-jobs/job-60b7b94cbb72b4fa0089db3f/repo/atlas-artifacts/heading.png";
    const { user, computer, open } = await openAcme(
      `Here.\n\nMEDIA:${SHOT}\n\nMEDIA:${DECK}`,
      "linux",
    );
    computer.macFiles.set(SHOT, {
      path: SHOT,
      name: "heading.png",
      folder: "~/Atlas/coding-jobs/job-60b7b94cbb72b4fa0089db3f/repo/atlas-artifacts",
      kind: "image",
      size: 9_754,
    });
    await open();

    const shot = await loadedCard("heading.png", (current) =>
      expect(current).toHaveTextContent("atlas-artifacts · 10 KB"),
    );
    await user.click(within(shot).getByRole("button", { name: "Show in folder" }));
    expect(computer.macFilesOpened).toEqual([[SHOT, "finder"]]);
    const gone = await loadedCard("Acme deck.pptx", (current) =>
      expect(current).toHaveTextContent("Not on this computer"),
    );
    for (const card of [shot, gone]) {
      expect(card).not.toHaveTextContent(/Mac|Finder/);
    }
  });

  it("is never taken for a file on the cloud computer", async () => {
    const { open } = await openAcme("Saved.\n\nMEDIA:/Volumes/T7/Archive/old pricing.pdf");
    await open();

    await loadedCard("old pricing.pdf", (current) =>
      expect(current).toHaveTextContent("Not on this computer"),
    );
    expect(screen.queryByText("This file isn't available")).toBeNull();
  });
});
