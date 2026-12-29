// PictureViewer: theme-matched backdrop, single click-to-zoom toggle, drag-to-pan guard,
// and staged HEIC attachment recognition and preview.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { StrictMode } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { EngineContext } from "../../src/renderer/api/engine-context";
import { PictureViewer } from "../../src/renderer/app/files/PictureViewer";
import { FileChips, type MessageFiles } from "../../src/renderer/app/session/ComposerFiles";
import { FakeEngine } from "./fake-engine";

afterEach(() => {
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

function stubBlobUrls() {
  class FakeURL extends URL {
    static override createObjectURL = vi.fn(() => "blob:viewer-pic");
    static override revokeObjectURL = vi.fn();
  }
  vi.stubGlobal("URL", FakeURL);
}

function renderViewer(onClose = vi.fn(), { strict = false } = {}) {
  stubBlobUrls();
  const engine = new FakeEngine();
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const bytes = new Uint8Array([137, 80, 78, 71]);
  const user = userEvent.setup();
  const tree = (
    <QueryClientProvider client={client}>
      <EngineContext value={engine as never}>
        <PictureViewer
          pictures={[
            {
              key: "zoom-test:shot",
              name: "harbour.png",
              mediaType: "image/png",
              read: async () => bytes,
            },
          ]}
          at={0}
          onClose={onClose}
        />
      </EngineContext>
    </QueryClientProvider>
  );
  render(strict ? <StrictMode>{tree}</StrictMode> : tree);
  return { user, onClose };
}

describe("PictureViewer theme backdrop and single click-to-zoom", () => {
  it("toggles zoom on single click of the image and updates cursor and zoom indicator", async () => {
    const onClose = vi.fn();
    const { user } = renderViewer(onClose);

    const dialog = await screen.findByRole("dialog", { name: "harbour.png" });
    const img = await within(dialog).findByRole("img", { name: "harbour.png" });
    const level = () => within(dialog).getByRole("status", { name: "Zoom level" });

    expect(img).toHaveAttribute("data-zoomed", "false");
    expect(img.className).toContain("cursor-zoom-in");
    expect(level().textContent).toBe("100%");

    await user.click(img);
    expect(img).toHaveAttribute("data-zoomed", "true");
    expect(img.className).toContain("cursor-zoom-out");
    expect(level().textContent).toBe("200%");
    expect(onClose).not.toHaveBeenCalled();

    await user.click(img);
    expect(img).toHaveAttribute("data-zoomed", "false");
    expect(img.className).toContain("cursor-zoom-in");
    expect(level().textContent).toBe("100%");
    expect(onClose).not.toHaveBeenCalled();
  });

  it("does not toggle zoom when the user drags to pan while zoomed", async () => {
    const { user } = renderViewer();
    const dialog = await screen.findByRole("dialog", { name: "harbour.png" });
    const img = await within(dialog).findByRole("img", { name: "harbour.png" });
    const stage = img.parentElement as HTMLElement;

    await user.click(img);
    expect(img).toHaveAttribute("data-zoomed", "true");

    fireEvent.pointerDown(stage, { button: 0, pointerId: 1, clientX: 200, clientY: 200 });
    fireEvent.pointerMove(stage, { button: 0, pointerId: 1, clientX: 260, clientY: 230 });
    fireEvent.pointerUp(stage, { button: 0, pointerId: 1, clientX: 260, clientY: 230 });
    fireEvent.click(img, { clientX: 260, clientY: 230 });

    expect(img).toHaveAttribute("data-zoomed", "true");
  });

  it("applies click-to-zoom pan offset once under StrictMode", async () => {
    renderViewer(vi.fn(), { strict: true });
    const dialog = await screen.findByRole("dialog", { name: "harbour.png" });
    const img = await within(dialog).findByRole("img", { name: "harbour.png" });
    const stage = img.parentElement as HTMLElement;
    vi.spyOn(stage, "getBoundingClientRect").mockReturnValue(new DOMRect(0, 0, 400, 300));

    fireEvent.click(img, { clientX: 250, clientY: 170 });

    expect(img.style.transform).toBe("translate(calc(-50% - 50px), calc(-50% - 20px))");
  });

  it("applies pinch-zoom pan offset once under StrictMode", async () => {
    renderViewer(vi.fn(), { strict: true });
    const dialog = await screen.findByRole("dialog", { name: "harbour.png" });
    const img = await within(dialog).findByRole("img", { name: "harbour.png" });
    const stage = img.parentElement as HTMLElement;
    vi.spyOn(stage, "getBoundingClientRect").mockReturnValue(new DOMRect(0, 0, 400, 300));

    fireEvent.wheel(stage, {
      ctrlKey: true,
      deltaY: -Math.log(2) / 0.01,
      clientX: 250,
      clientY: 170,
    });

    expect(img.style.transform).toBe("translate(calc(-50% - 50px), calc(-50% - 20px))");
  });
});

describe("HEIC attachment recognition and staged preview", () => {
  it("renders a staged HEIC thumbnail preview with graceful fallback when decoding fails", async () => {
    stubBlobUrls();
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const heicFile = new File(["raw heic bytes"], "IMG_0042.HEIC", { type: "image/heic" });
    const files: MessageFiles = {
      files: [heicFile],
      refusal: null,
      add: () => undefined,
      replace: () => undefined,
      remove: () => undefined,
      clear: () => undefined,
      keep: () => undefined,
      onPaste: () => undefined,
    };

    render(
      <QueryClientProvider client={client}>
        <FileChips files={files} />
      </QueryClientProvider>,
    );

    const preview = screen.getByLabelText("HEIC photo: IMG_0042.HEIC");
    expect(preview).toHaveAttribute("data-heic-preview", "");
    expect(screen.getByText("IMG_0042.HEIC")).toBeInTheDocument();

    const img = await within(preview).findByRole("img", { name: "IMG_0042.HEIC" });
    fireEvent.error(img);
    expect(within(preview).getByText("HEIC")).toBeInTheDocument();
  });
});
