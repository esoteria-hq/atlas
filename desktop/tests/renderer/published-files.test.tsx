// Published cloud results use the real API sources and safe Downloads boundary. The Trail ("What
// Atlas did") left the rail; it is reached from ⌘K.
import { act, screen, within, waitFor } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import type { ArtifactView } from "../../src/contract/generated";
import { FakeEngine } from "./fake-engine";
import { openMainWindow, searchTo } from "./open-main-window";

it("finds and downloads a retained result from the Trail without a chat", async () => {
  const engine = new FakeEngine();
  engine.publishedFiles.set("file1", {
    id: "file1",
    task_id: "gone-task",
    session_id: "gone-chat",
    reply_id: null,
    name: "numbers.csv",
    kind: "text",
    media_type: "text/csv",
    size: 9,
    digest: "test-digest",
    created_at: 1791696600,
  });
  engine.publishedBytes.set("file1", new TextEncoder().encode("Atlas,42\n"));
  const { user, computer } = await openMainWindow({
    engine,
  });
  await searchTo(user, "What Atlas did");
  await user.click(await screen.findByRole("button", { name: /numbers.csv/ }));
  const file = await screen.findByRole("article", { name: "numbers.csv" });
  // A CSV reads in the sheet grid: its one row is row 1.
  const grid = await within(file).findByRole("table", { name: "numbers.csv" });
  expect(within(grid).getByRole("rowheader", { name: "1" })).toBeInTheDocument();
  expect(within(grid).getByRole("cell", { name: "Atlas" })).toBeInTheDocument();
  await user.click(within(file).getByRole("button", { name: /^Download/ }));
  await waitFor(() =>
    expect(computer.downloads).toEqual([
      { name: "numbers.csv", bytes: [...new TextEncoder().encode("Atlas,42\n")] },
    ]),
  );
  expect(engine.calls).toContain("artifact.read");
});

it.each(["image", "video"] as const)(
  "previews retained %s bytes and releases them on Close",
  async (kind) => {
    const create = vi.fn(() => "blob:retained-media");
    const revoke = vi.fn();
    class PreviewURL extends URL {
      static createObjectURL = create;
      static revokeObjectURL = revoke;
    }
    vi.stubGlobal("URL", PreviewURL);
    try {
      const engine = new FakeEngine();
      engine.publishedFiles.set("media", {
        id: "media",
        task_id: "gone-task",
        session_id: "gone-chat",
        reply_id: null,
        name: kind === "image" ? "demo.png" : "demo.mp4",
        kind,
        media_type: kind === "image" ? "image/png" : "video/mp4",
        size: 3,
        digest: "test-digest",
        created_at: 1791696600,
      });
      engine.publishedBytes.set("media", new Uint8Array([1, 2, 3]));
      const { user } = await openMainWindow({ engine });
      await searchTo(user, "What Atlas did");
      await user.click(await screen.findByRole("button", { name: /demo\.(png|mp4)/ }));
      // A picture opens large in the middle of the window; a video beside the list.
      const file =
        kind === "image"
          ? await screen.findByRole("dialog", { name: "demo.png" })
          : await screen.findByRole("article", { name: "demo.mp4" });
      const media =
        kind === "image"
          ? await within(file).findByRole("img", { name: "demo.png" })
          : await within(file).findByLabelText("demo.mp4");
      await waitFor(() => expect(media).toHaveAttribute("src", "blob:retained-media"));
      expect(create).toHaveBeenCalledTimes(1);
      await user.click(
        within(file).getByRole("button", { name: kind === "image" ? "Close picture" : "Close" }),
      );
      expect(revoke).toHaveBeenCalledWith("blob:retained-media");
      expect(engine.calls).toContain("artifact.read");
    } finally {
      vi.unstubAllGlobals();
    }
  },
);

/** `name` kept as a published file of `kind` holding `bytes`. */
function published(engine: FakeEngine, name: string, kind: ArtifactView["kind"], bytes: string) {
  engine.publishedFiles.set(name, {
    id: name,
    task_id: "gone-task",
    session_id: "gone-chat",
    reply_id: null,
    name,
    kind,
    media_type: "application/octet-stream",
    size: bytes.length,
    digest: "digest",
    created_at: 1791696600,
  });
  engine.publishedBytes.set(name, new TextEncoder().encode(bytes));
}

async function opened(engine: FakeEngine, name: string) {
  const { user } = await openMainWindow({ engine });
  await searchTo(user, "What Atlas did");
  await user.click(await screen.findByRole("button", { name: new RegExp(name) }));
  return screen.findByRole("article", { name });
}

it("requests an Office PDF preview and preserves text fallback when unavailable", async () => {
  const engine = new FakeEngine();
  published(engine, "proposal.docx", "office", "Legacy proposal words");
  await opened(engine, "proposal.docx");
  await waitFor(() => expect(engine.calls).toContain("artifact.preview"));
  expect(await screen.findByText("Legacy proposal words")).toBeInTheDocument();
  expect(engine.calls).toContain("artifact.text");
});

it("shows a deck it can't draw as its slides' words, calmly, with Retry", async () => {
  const engine = new FakeEngine();
  published(
    engine,
    "pitch.pptx",
    "office",
    "<!-- Slide number: 1 -->\n# Why now\nBusywork costs a day a week.\n\n### Notes:\nOpen with the promise.\n",
  );
  const file = await opened(engine, "pitch.pptx");

  expect(await within(file).findByRole("heading", { name: "Slide 1" })).toBeVisible();
  expect(within(file).getByRole("heading", { name: "Why now" })).toBeVisible();
  expect(within(file).getByRole("heading", { name: "Speaker notes" })).toBeVisible();
  expect(within(file).queryByText(/Slide number|### Notes/)).toBeNull();
  expect(within(file).queryByRole("alert")).toBeNull();
  expect(within(file).getByRole("status")).toHaveTextContent(
    "Atlas couldn't draw these slides here, so these are their words.",
  );
  expect(within(file).getByRole("button", { name: "Retry preview" })).toBeVisible();
});

it("asks again by itself while a deck's pages are still being drawn", async () => {
  const engine = new FakeEngine();
  published(engine, "pitch.pptx", "office", "<!-- Slide number: 1 -->\n# Why now\n");
  engine.stillDrawing.add("pitch.pptx");
  const file = await opened(engine, "pitch.pptx");

  // The preview asks again a second after the engine says it is still drawing.
  await waitFor(() =>
    expect(engine.calls.filter((call) => call === "artifact.preview")).toHaveLength(2),
  );
  expect(await within(file).findByRole("heading", { name: "Why now" })).toBeVisible();
});

it("keeps a CSV's last row when its words were cut at a line's end", async () => {
  const engine = new FakeEngine();
  published(engine, "leads.csv", "text", "name,company\nPriya,Acme\n");
  engine.publishedCut.add("leads.csv");
  const file = await opened(engine, "leads.csv");

  const grid = await within(file).findByRole("table", { name: "leads.csv" });
  expect(within(grid).getByRole("cell", { name: "Acme" })).toBeVisible();
});

it("says when a CSV's words were cut, showing only its whole rows", async () => {
  const engine = new FakeEngine();
  published(engine, "leads.csv", "text", "name,company\nPriya,Acme\nTom,Glo");
  engine.publishedCut.add("leads.csv");
  const file = await opened(engine, "leads.csv");

  const grid = await within(file).findByRole("table", { name: "leads.csv" });
  expect(within(grid).getByRole("cell", { name: "Acme" })).toBeVisible();
  expect(within(grid).queryByRole("cell", { name: "Glo" })).toBeNull();
  expect(file).toHaveTextContent(
    "Showing the first 2 rows and 2 columns of this sheet. Download it for the rest.",
  );
});

it("keeps an open preview as it is when the window comes back into view", async () => {
  const engine = new FakeEngine();
  published(engine, "terms.pdf", "pdf", "%PDF-1.7");
  await opened(engine, "terms.pdf");
  await waitFor(() => expect(engine.calls).toContain("artifact.read"));
  const reads = engine.calls.filter((call) => call === "artifact.read").length;

  const visibility = vi.spyOn(document, "visibilityState", "get").mockReturnValue("hidden");
  await act(async () => void window.dispatchEvent(new Event("visibilitychange")));
  visibility.mockReturnValue("visible");
  await act(async () => void window.dispatchEvent(new Event("visibilitychange")));
  visibility.mockRestore();

  await new Promise((settled) => setTimeout(settled, 50));
  expect(engine.calls.filter((call) => call === "artifact.read")).toHaveLength(reads);
});
