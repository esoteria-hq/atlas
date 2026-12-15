import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { ArtifactView } from "../../src/contract/generated";
import { EngineContext } from "../../src/renderer/api/engine-context";
import { PictureViewer } from "../../src/renderer/app/files/PictureViewer";
import { FakeChatExtras, noExtras } from "./fake-chat-extras";
import { FakeEngine } from "./fake-engine";
import { NOTES } from "./file-cards-world";
import { openMainWindow } from "./open-main-window";
import { openFromRail, sessionLog } from "./open-session";

afterEach(() => {
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

const imageFile = (name: string, type = "image/png") =>
  new File([new Uint8Array([137, 80, 78, 71, 13, 10, 26, 10])], name, { type });

function stubPreviewUrls() {
  class PreviewURL extends URL {
    static override createObjectURL = vi.fn(() => "blob:markup-preview");
    static override revokeObjectURL = vi.fn();
  }
  vi.stubGlobal("URL", PreviewURL);
}

function mockCanvasRect(canvas: Element, width = 1000, height = 500) {
  vi.spyOn(canvas, "getBoundingClientRect").mockReturnValue({
    x: 0,
    y: 0,
    left: 0,
    top: 0,
    right: width,
    bottom: height,
    width,
    height,
    toJSON: () => ({}),
  });
}

async function openSessionWithChart(
  extras = new FakeChatExtras(),
  answer = "Here is the chart.\n\nMEDIA:work/landing.png",
) {
  const engine = new FakeEngine();
  const chart: ArtifactView = {
    ...NOTES,
    id: "landing-chart",
    name: "landing.png",
    kind: "image",
    media_type: "image/png",
    size: 32,
    source_path: "work/landing.png",
  };
  engine.publishedFiles.set(chart.id, chart);
  engine.publishedBytes.set(chart.id, new TextEncoder().encode("png bytes"));
  engine.seed(
    "acme",
    [
      ["rep", "Show me the landing page"],
      ["atlas", answer],
    ],
    "Acme",
  );
  const page = await openMainWindow({
    engine,
    sources: extras.sources,
  });
  await openFromRail("Acme");
  await within(sessionLog()).findByText("Here is the chart.");
  return { ...page, engine, chart };
}

describe("interactive image markup", () => {
  it("marks up a staged composer image with pins, stroke, arrow, undo/clear, and replaces it with pin notes", async () => {
    stubPreviewUrls();
    const { user } = await openSessionWithChart();

    await user.upload(screen.getByLabelText("Files to attach"), imageFile("hero.png"));
    expect(screen.getByText("hero.png")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Mark up hero.png" }));
    const dialog = await screen.findByRole("dialog", { name: "hero.png" });
    const canvas = await within(dialog).findByTestId("markup-canvas");
    mockCanvasRect(canvas, 1000, 500);

    const applyButton = within(dialog).getByRole("button", { name: "Apply markup" });
    expect(applyButton).toBeDisabled();

    // Drop two pins and give them notes.
    fireEvent.pointerDown(canvas, { button: 0, clientX: 240, clientY: 270 });
    fireEvent.pointerDown(canvas, { button: 0, clientX: 750, clientY: 125 });

    const note1 = within(dialog).getByRole("textbox", { name: "Note for pin 1" });
    const note2 = within(dialog).getByRole("textbox", { name: "Note for pin 2" });
    await user.type(note1, "Raise contrast on CTA");
    await user.type(note2, "Align header logo");

    // Draw a freehand stroke and an arrow, then test Undo and Clear.
    await user.click(within(dialog).getByRole("radio", { name: "Draw" }));
    fireEvent.pointerDown(canvas, { button: 0, pointerId: 1, clientX: 100, clientY: 100 });
    fireEvent.pointerMove(canvas, { button: 0, pointerId: 1, clientX: 200, clientY: 150 });
    fireEvent.pointerUp(canvas, { button: 0, pointerId: 1, clientX: 200, clientY: 150 });
    expect(canvas.querySelectorAll("polyline")).toHaveLength(1);

    await user.click(within(dialog).getByRole("radio", { name: "Arrow" }));
    await user.click(within(dialog).getByRole("radio", { name: "Blue" }));
    fireEvent.pointerDown(canvas, { button: 0, pointerId: 2, clientX: 300, clientY: 300 });
    fireEvent.pointerMove(canvas, { button: 0, pointerId: 2, clientX: 500, clientY: 350 });
    fireEvent.pointerUp(canvas, { button: 0, pointerId: 2, clientX: 500, clientY: 350 });
    expect(canvas.querySelectorAll("line")).toHaveLength(1);

    // Undo removes the arrow, keeping the stroke and pins.
    await user.click(within(dialog).getByRole("button", { name: "Undo" }));
    expect(canvas.querySelectorAll("line")).toHaveLength(0);
    expect(canvas.querySelectorAll("polyline")).toHaveLength(1);
    expect(canvas.querySelectorAll("[data-markup-pin]")).toHaveLength(2);

    // Clear removes everything and disables Apply markup, then re-drop two pins + arrow + stroke.
    await user.click(within(dialog).getByRole("button", { name: "Clear" }));
    expect(applyButton).toBeDisabled();
    expect(within(dialog).queryByRole("textbox", { name: "Note for pin 1" })).toBeNull();

    await user.click(within(dialog).getByRole("radio", { name: "Pin" }));
    fireEvent.pointerDown(canvas, { button: 0, clientX: 240, clientY: 270 });
    fireEvent.pointerDown(canvas, { button: 0, clientX: 750, clientY: 125 });
    await user.type(
      within(dialog).getByRole("textbox", { name: "Note for pin 1" }),
      "Raise contrast on CTA",
    );
    await user.type(
      within(dialog).getByRole("textbox", { name: "Note for pin 2" }),
      "Align header logo",
    );

    await user.click(within(dialog).getByRole("radio", { name: "Draw" }));
    fireEvent.pointerDown(canvas, { button: 0, pointerId: 3, clientX: 100, clientY: 100 });
    fireEvent.pointerMove(canvas, { button: 0, pointerId: 3, clientX: 250, clientY: 180 });
    fireEvent.pointerUp(canvas, { button: 0, pointerId: 3, clientX: 250, clientY: 180 });

    await user.click(within(dialog).getByRole("radio", { name: "Arrow" }));
    fireEvent.pointerDown(canvas, { button: 0, pointerId: 4, clientX: 300, clientY: 200 });
    fireEvent.pointerMove(canvas, { button: 0, pointerId: 4, clientX: 600, clientY: 250 });
    fireEvent.pointerUp(canvas, { button: 0, pointerId: 4, clientX: 600, clientY: 250 });

    expect(applyButton).toBeEnabled();
    await user.click(applyButton);

    await waitFor(() => expect(screen.queryByRole("dialog", { name: "hero.png" })).toBeNull());
    expect(screen.queryByText("hero.png")).toBeNull();
    expect(screen.getByText("hero-marked.png")).toBeInTheDocument();
    expect(screen.getByRole("textbox", { name: "Message Atlas" })).toHaveValue(
      "Marked up hero-marked.png:\n" +
        "Pin 1 (24%, 54%): Raise contrast on CTA\n" +
        "Pin 2 (75%, 25%): Align header logo",
    );
  });

  it("marks up an Atlas chat image and stages the marked file while preserving existing composer text", async () => {
    stubPreviewUrls();
    const { user } = await openSessionWithChart();

    const composer = screen.getByRole("textbox", { name: "Message Atlas" });
    await user.type(composer, "Please update the landing page.");

    const card = await within(sessionLog()).findByRole("group", { name: "landing.png" });
    await user.click(within(card).getByRole("button", { name: "Mark up" }));

    const dialog = await screen.findByRole("dialog", { name: "landing.png" });
    const canvas = await within(dialog).findByTestId("markup-canvas");
    mockCanvasRect(canvas, 1000, 1000);

    fireEvent.pointerDown(canvas, { button: 0, clientX: 400, clientY: 300 });
    await user.type(
      within(dialog).getByRole("textbox", { name: "Note for pin 1" }),
      "Shorten headline",
    );

    await user.click(within(dialog).getByRole("button", { name: "Apply markup" }));

    await waitFor(() => expect(screen.queryByRole("dialog", { name: "landing.png" })).toBeNull());
    expect(screen.getByText("landing-marked.png")).toBeInTheDocument();
    expect(composer).toHaveValue(
      "Please update the landing page.\n\n" +
        "Marked up landing-marked.png:\n" +
        "Pin 1 (40%, 30%): Shorten headline",
    );
  });

  it("enters markup mode from PictureViewer header and exits markup mode on first Escape", async () => {
    stubPreviewUrls();
    const { user } = await openSessionWithChart();

    await user.click(await within(sessionLog()).findByRole("button", { name: "Open landing.png" }));
    const dialog = await screen.findByRole("dialog", { name: "landing.png" });
    await user.click(within(dialog).getByRole("button", { name: "Mark up" }));
    const canvas = await within(dialog).findByTestId("markup-canvas");
    mockCanvasRect(canvas, 1000, 1000);

    // First Escape returns to view mode rather than closing the viewer.
    await user.keyboard("{Escape}");
    expect(within(dialog).queryByTestId("markup-canvas")).toBeNull();
    expect(within(dialog).getByRole("button", { name: "Mark up" })).toBeInTheDocument();

    // Enter markup again, drop a pin, and apply.
    await user.click(within(dialog).getByRole("button", { name: "Mark up" }));
    const canvasAgain = await within(dialog).findByTestId("markup-canvas");
    mockCanvasRect(canvasAgain, 1000, 1000);
    fireEvent.pointerDown(canvasAgain, { button: 0, clientX: 500, clientY: 500 });
    await user.click(within(dialog).getByRole("button", { name: "Apply markup" }));

    await waitFor(() => expect(screen.queryByRole("dialog", { name: "landing.png" })).toBeNull());
    expect(screen.getByText("landing-marked.png")).toBeInTheDocument();
  });

  it("hides Mark up when messageFiles is disabled or outside a chat session", async () => {
    stubPreviewUrls();
    const { user } = await openSessionWithChart(noExtras());

    const card = await within(sessionLog()).findByRole("group", { name: "landing.png" });
    expect(within(card).queryByRole("button", { name: "Mark up" })).toBeNull();

    await user.click(within(card).getByRole("button", { name: "View" }));
    const viewer = await screen.findByRole("dialog", { name: "landing.png" });
    expect(within(viewer).queryByRole("button", { name: "Mark up" })).toBeNull();
    await user.keyboard("{Escape}");

    // Outside a session: no BoxHandlesContext, so Mark up stays hidden even with messageFiles on.
    const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const outsideEngine = new FakeEngine();
    const bytes = new Uint8Array([137, 80, 78, 71]);
    render(
      <QueryClientProvider client={queryClient}>
        <EngineContext value={outsideEngine as never}>
          <PictureViewer
            pictures={[
              {
                key: "outside:shot",
                name: "outside.png",
                mediaType: "image/png",
                read: async () => bytes,
              },
            ]}
            at={0}
            onClose={() => undefined}
          />
        </EngineContext>
      </QueryClientProvider>,
    );
    const outsideViewer = await screen.findByRole("dialog", { name: "outside.png" });
    await within(outsideViewer).findByRole("img", { name: "outside.png" });
    expect(within(outsideViewer).queryByRole("button", { name: "Mark up" })).toBeNull();
  });

  it("marks up a sent user image thumbnail and stages the marked copy into the composer", async () => {
    stubPreviewUrls();
    const { user, engine } = await openSessionWithChart();

    await user.upload(screen.getByLabelText("Files to attach"), imageFile("draft.png"));
    await user.type(screen.getByRole("textbox", { name: "Message Atlas" }), "Check this{Enter}");
    await engine.nextRun();

    const sent = await within(sessionLog()).findByRole("list", { name: "Pictures you sent" });
    await user.click(within(sent).getByRole("button", { name: "Mark up draft.png" }));

    const dialog = await screen.findByRole("dialog", { name: "draft.png" });
    const canvas = await within(dialog).findByTestId("markup-canvas");
    mockCanvasRect(canvas, 1000, 1000);
    fireEvent.pointerDown(canvas, { button: 0, clientX: 600, clientY: 400 });
    await user.type(
      within(dialog).getByRole("textbox", { name: "Note for pin 1" }),
      "Fix spacing here",
    );
    await user.click(within(dialog).getByRole("button", { name: "Apply markup" }));

    await waitFor(() => expect(screen.queryByRole("dialog", { name: "draft.png" })).toBeNull());
    expect(screen.getByText("draft-marked.png")).toBeInTheDocument();
    expect(screen.getByRole("textbox", { name: "Message Atlas" })).toHaveValue(
      "Marked up draft-marked.png:\nPin 1 (60%, 40%): Fix spacing here",
    );
  });
});
