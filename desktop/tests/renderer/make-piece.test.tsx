// An opened piece on Make: full-width focus reader with a slim top bar holding the title, inline
// segmented versions, Details popover (with metadata, Save to Drive, and two-press Delete),
// Download (⌘Return), the box that changes it at the foot, and Back or Escape to the tile.
import { act, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { MAKING_EVERY_MS } from "../../src/renderer/app/make/MakePage";
import { pastWhenOf } from "../../src/renderer/lib/time";
import { FakeEngine } from "./fake-engine";
import { engineDoes } from "./open-session";
import { makeBox, openMake, publish, sentIn, tiles } from "./make-world";

afterEach(() => vi.useRealTimers());

const opened = () => document.querySelector<HTMLElement>("[data-piece-open]");
const detailsPopover = () =>
  within(opened() as HTMLElement).getByRole("complementary", { name: "Details" });

async function makeTwoVersions(engine: FakeEngine) {
  const window = await openMake(engine);
  await window.user.click(screen.getByRole("button", { name: /^What to make: / }));
  await window.user.click(await screen.findByRole("menuitemradio", { name: "Deck" }));
  await window.user.type(makeBox(), "the Acme renewal{Enter}");
  const run = await engine.nextRun();
  run.complete("Here is the deck.");
  const now = Date.now() / 1000;
  publish(engine, {
    name: "Acme v1.pptx",
    kind: "office",
    session_id: run.sessionId,
    created_at: now - 20,
  });
  publish(engine, {
    name: "Acme v2.pptx",
    kind: "office",
    session_id: run.sessionId,
    created_at: now - 10,
  });
  await act(() => vi.advanceTimersByTimeAsync(MAKING_EVERY_MS + 100));
  return { ...window, run };
}

it("opens a tile in full-width focus mode, keeps Details on demand, and Escape brings focus back", async () => {
  const engine = new FakeEngine();
  publish(engine, { name: "Harbour.png" });
  publish(engine, { name: "Dunes.png" });
  const { user } = await openMake(engine);
  await waitFor(() => expect(tiles()).toHaveLength(2));
  const second = tiles()[1];
  second?.focus();
  await user.keyboard("{Enter}");
  expect(opened()).not.toBeNull();
  expect(tiles()).toHaveLength(0);
  expect(makeBox).toThrow();
  expect(screen.getByRole("heading", { level: 1, name: "Dunes" })).toBeVisible();
  expect(screen.queryByRole("region", { name: "Versions" })).toBeNull();
  expect(opened()?.querySelector("[data-details-popover]")).toBeNull();
  expect(opened()?.querySelector(".dotlight")).toBeNull();
  expect(document.querySelectorAll("[data-main-key]")).toHaveLength(1);
  expect(document.querySelector("[data-main-key]")).toHaveTextContent("Download");

  await user.click(within(opened() as HTMLElement).getByRole("button", { name: "Details" }));
  expect(within(detailsPopover()).getByText("Dunes.png")).toBeVisible();
  expect(within(detailsPopover()).getByText("Image")).toBeVisible();
  await user.keyboard("{Escape}");
  expect(opened()?.querySelector("[data-details-popover]")).toBeNull();
  expect(opened()).not.toBeNull();

  (document.querySelector("[data-piece-frame]") as HTMLElement).focus();
  await user.keyboard("{Escape}");
  await waitFor(() => expect(opened()).toBeNull());
  await waitFor(() => expect(document.activeElement).toBe(tiles()[1]));
});

it("shows the top bar's Back on an open piece, and Back stays on Make, back on the tile that opened it", async () => {
  const engine = new FakeEngine();
  publish(engine, { name: "Harbour.png" });
  publish(engine, { name: "Dunes.png" });
  const { user } = await openMake(engine);
  await waitFor(() => expect(tiles()).toHaveLength(2));
  const bar = screen.getByRole("navigation", { name: "Breadcrumb" });
  const dunes = () => screen.getByRole("button", { name: /^Dunes\.png,/ });
  await user.click(dunes());
  expect(opened()).not.toBeNull();
  await waitFor(() => expect(document.title).toBe("Dunes.png · Make · Atlas"));
  await user.click(within(bar).getByRole("button", { name: "Back" }));
  await waitFor(() => expect(opened()).toBeNull());
  expect(screen.getByRole("heading", { level: 1, name: "Make" })).toBeVisible();
  await waitFor(() => expect(document.activeElement).toBe(dunes()));
  // And Make's own way back is the Library, which keeps what is made.
  await user.click(within(bar).getByRole("button", { name: "Library" }));
  expect(await screen.findByRole("heading", { level: 1, name: "Library" })).toBeVisible();
});

it("shows inline segmented versions beside the title, defaults to newest, and names an older one in the words sent", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  const engine = new FakeEngine();
  const { user, run } = await makeTwoVersions(engine);
  await waitFor(() => expect(tiles()).toHaveLength(1));
  await user.click(tiles()[0] as HTMLElement);
  const versions = await screen.findByRole("region", { name: "Versions" });
  expect(document.querySelector("[data-piece-bar]")?.contains(versions)).toBe(true);
  const keys = within(versions).getAllByRole("button");
  expect(keys.map((key) => key.getAttribute("aria-label"))).toEqual([
    "Version 1, Acme v1.pptx",
    "Version 2, Acme v2.pptx",
  ]);
  expect(keys[1]).toHaveAttribute("aria-pressed", "true");
  await user.click(keys[0] as HTMLElement);
  expect(keys[0]).toHaveAttribute("aria-pressed", "true");

  await user.type(
    screen.getByRole("textbox", { name: "Say what to change" }),
    "make it warmer{Enter}",
  );
  await waitFor(() =>
    expect(sentIn(engine, run.sessionId).at(-1)).toBe("About Acme v1.pptx: make it warmer"),
  );
  await user.click(within(opened() as HTMLElement).getByRole("button", { name: "Details" }));
  expect(within(detailsPopover()).getByText("the Acme renewal")).toBeVisible();
});

it("breathes in the sheet until the picture's bytes arrive, then shows the picture", async () => {
  const engine = new FakeEngine();
  publish(engine, { name: "Harbour.png" });
  const read = engine.handlers["artifact.read"];
  const held: (() => void)[] = [];
  engine.handlers["artifact.read"] = (params, exchange) => {
    held.push(() => read(params, exchange));
  };
  const { user } = await openMake(engine);
  await waitFor(() => expect(tiles()).toHaveLength(1));
  await user.click(tiles()[0] as HTMLElement);
  const waiting = within(opened() as HTMLElement).getByRole("status", {
    name: "Opening the picture",
  });
  expect(waiting.querySelectorAll(".animate-skeleton").length).toBeGreaterThan(0);
  expect(opened()?.querySelector("[data-piece-picture]")).toBeNull();
  engine.handlers["artifact.read"] = read;
  await engineDoes(() => held.splice(0).forEach((answer) => answer()));
  await waitFor(() => expect(opened()?.querySelector("[data-piece-picture]")).not.toBeNull());
  expect(waiting).not.toBeInTheDocument();
});

async function openHarbour(options: Parameters<typeof openMake>[1] = {}) {
  const engine = new FakeEngine();
  publish(engine, { name: "Harbour.png" });
  const window = await openMake(engine, options);
  await waitFor(() => expect(tiles()).toHaveLength(1));
  await window.user.click(tiles()[0] as HTMLElement);
  return { ...window, piece: within(opened() as HTMLElement) };
}

it("offers Show in Finder for the copy Download saved, and shows that copy", async () => {
  const { user, computer, piece } = await openHarbour();
  expect(piece.queryByRole("button", { name: "Show in Finder" })).toBeNull();
  await user.click(piece.getByRole("button", { name: /^Download/ }));
  await user.click(await piece.findByRole("button", { name: "Show in Finder" }));
  expect(computer.downloadsShown).toEqual(["/Users/you/Downloads/Harbour.png"]);
});

it("says Show in folder off a Mac", async () => {
  const { user, computer, piece } = await openHarbour({ platform: "linux" });
  await user.click(piece.getByRole("button", { name: /^Download/ }));
  await user.click(await piece.findByRole("button", { name: "Show in folder" }));
  expect(computer.downloadsShown).toEqual(["/Users/you/Downloads/Harbour.png"]);
  expect(piece.queryByRole("button", { name: "Show in Finder" })).toBeNull();
});

it("offers nothing to show when the copy couldn't be saved", async () => {
  const shown: string[] = [];
  const { user, piece } = await openHarbour({
    bridge: {
      files: {
        saveToDownloads: async () => null,
        showDownload: async (path) => {
          shown.push(path);
          return true;
        },
      },
    },
  });
  await user.click(piece.getByRole("button", { name: /^Download/ }));
  await screen.findByText("Atlas couldn't save it to Downloads.");
  expect(piece.queryByRole("button", { name: /^Show in/ })).toBeNull();
  expect(shown).toEqual([]);
});

it("a change to a piece made in an earlier window reaches its chat through the box at its foot", async () => {
  const engine = new FakeEngine();
  engine.seed("chat-earlier", [
    ["rep", "Make a deck: the Acme renewal"],
    ["atlas", "Here is the deck."],
  ]);
  publish(engine, { name: "Acme.pptx", kind: "office", session_id: "chat-earlier" });
  const { user } = await openMake(engine);
  await waitFor(() => expect(tiles()).toHaveLength(1));
  await user.click(tiles()[0] as HTMLElement);
  await user.type(
    await screen.findByRole("textbox", { name: "Say what to change" }),
    "make it warmer{Enter}",
  );
  await waitFor(() => expect(sentIn(engine, "chat-earlier").at(-1)).toBe("make it warmer"));
});

it("stands a piece's own cover where its preview can't be drawn, with Retry under it", async () => {
  const engine = new FakeEngine();
  publish(engine, { name: "Q4 recap.pptx", kind: "office" });
  for (const method of ["artifact.preview", "artifact.text"] as const)
    engine.handlers[method] = (_params, { refuse }) =>
      refuse({ code: -32603, message: "It can't be read." });
  const { user } = await openMake(engine);
  await waitFor(() => expect(tiles()).toHaveLength(1));
  await user.click(tiles()[0] as HTMLElement);
  const stage = await waitFor(() => {
    const found = opened()?.querySelector<HTMLElement>("[data-no-preview]");
    if (!found) throw new Error("no cover yet");
    return found;
  });
  expect(stage.querySelector("[data-cover-art=deck]")).toHaveTextContent("Q4 recap");
  expect(within(stage).getByRole("button", { name: "Retry preview" })).toBeVisible();
});

it("deletes only on a second press within 4 s inside Details, and resets after", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  const engine = new FakeEngine();
  publish(engine, { name: "Harbour.png" });
  publish(engine, { name: "Dunes.png" });
  const { user } = await openMake(engine);
  await waitFor(() => expect(tiles()).toHaveLength(2));
  await user.click(tiles()[0] as HTMLElement);
  await user.click(within(opened() as HTMLElement).getByRole("button", { name: "Details" }));
  await user.click(within(detailsPopover()).getByRole("button", { name: "Delete" }));
  const key = await within(detailsPopover()).findByRole("button", { name: "Delete for good" });
  expect(engine.calls).not.toContain("artifact.delete");
  await act(() => vi.advanceTimersByTimeAsync(4_100));
  expect(within(detailsPopover()).queryByRole("button", { name: "Delete for good" })).toBeNull();
  expect(key).toHaveAccessibleName("Delete");
  await user.click(key);
  await user.click(
    await within(detailsPopover()).findByRole("button", { name: "Delete for good" }),
  );
  await waitFor(() => expect(engine.calls).toContain("artifact.delete"));
  await waitFor(() => expect(opened()).toBeNull());
  await waitFor(() => expect(document.activeElement?.getAttribute("aria-label")).toMatch(/^Dunes/));
});

it("keeps Say what to change at its foot, and shows origin and time inside Details", async () => {
  const engine = new FakeEngine();
  engine.stored.session("chat-q4").title = "Will you hit the quarter";
  engine.stored.store("chat-q4", "rep", "Will we hit the quarter?");
  const at = Date.now() / 1000 - 600;
  publish(engine, {
    name: "Q4 pipeline review.pptx",
    kind: "office",
    media_type: "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    session_id: "chat-q4",
    created_at: at,
  });
  const { user } = await openMake(engine);
  await waitFor(() => expect(tiles()).toHaveLength(1));
  await user.click(tiles()[0] as HTMLElement);
  const box = screen.getByRole("textbox", { name: "Say what to change" });
  expect(document.querySelector("[data-change-dock]")).toContainElement(box);
  await user.click(box);
  await user.keyboard("which deal decides it?{Enter}");
  await waitFor(() => expect(sentIn(engine, "chat-q4")).toContain("which deal decides it?"));
  await user.click(within(opened() as HTMLElement).getByRole("button", { name: "Details" }));
  expect(within(detailsPopover()).getByText("Made by Atlas from")).toBeVisible();
  expect(await within(detailsPopover()).findByText("Will you hit the quarter")).toBeVisible();
  expect(within(detailsPopover()).getByText(pastWhenOf(at * 1000, new Date()))).toBeVisible();
});

it("toggles Share inline from BarActions on an opened Canvas or piece to create and revoke a link", async () => {
  const engine = new FakeEngine();
  const canvas = publish(engine, {
    id: "canvas-make-share",
    name: "Revenue board.canvas.tsx",
    kind: "canvas",
    session_id: "chat-canvas",
  });
  const { user } = await openMake(engine);
  await waitFor(() => expect(tiles()).toHaveLength(1));
  await user.click(tiles()[0] as HTMLElement);

  const bar = document.querySelector("[data-piece-bar]") as HTMLElement;
  const shareKey = within(bar).getByRole("button", { name: "Share" });
  expect(shareKey).toHaveAttribute("aria-pressed", "false");
  await user.click(shareKey);
  expect(shareKey).toHaveAttribute("aria-pressed", "true");

  const panel = await screen.findByRole("region", { name: `Sharing ${canvas.name}` });
  await user.click(within(panel).getByRole("button", { name: "Make link" }));
  expect(await within(panel).findByText("Anyone with the link")).toBeInTheDocument();
  expect(engine.requests.find((r) => r.method === "share.create")?.params).toEqual({
    file_id: canvas.id,
    expires_in_days: 7,
  });

  await user.click(within(panel).getByRole("button", { name: "Revoke" }));
  await waitFor(() =>
    expect(engine.requests.find((r) => r.method === "share.revoke")).toBeDefined(),
  );

  await user.click(shareKey);
  expect(shareKey).toHaveAttribute("aria-pressed", "false");
  expect(screen.queryByRole("region", { name: `Sharing ${canvas.name}` })).toBeNull();
});
