// PictureViewer: theme-matched backdrop, single click-to-zoom toggle, drag-to-pan guard,
// and staged HEIC attachment recognition and preview.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { EngineContext } from "../../src/renderer/api/engine-context";
import { PictureViewer } from "../../src/renderer/app/files/PictureViewer";
import { viewedPicture } from "../../src/renderer/app/files/viewed-pictures";
import { FileChips, type MessageFiles } from "../../src/renderer/app/session/ComposerFiles";
import { drawsPicture, isHeicFile, isPictureAttachment } from "../../src/renderer/lib/extras-words";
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

function renderViewer(onClose = vi.fn()) {
  stubBlobUrls();
  const engine = new FakeEngine();
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const bytes = new Uint8Array([137, 80, 78, 71]);
  const user = userEvent.setup();
  render(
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
    </QueryClientProvider>,
  );
  return { user, onClose };
}

describe("PictureViewer theme backdrop and single click-to-zoom", () => {
  it("uses theme-matched bg-paper backdrop rather than hardcoded black", async () => {
    renderViewer();
    const dialog = await screen.findByRole("dialog", { name: "harbour.png" });
    expect(dialog.className).toContain("bg-paper");
    expect(dialog.className).not.toContain("bg-black");
    expect(dialog.className).not.toContain("rgba(18,17,23");
  });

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
});

describe("HEIC attachment recognition and staged preview", () => {
  it("recognizes HEIC/HEIF by type or extension while keeping drawsPicture native-only", () => {
    const heic = { name: "IMG_1001.HEIC", type: "image/heic" };
    const heifNoType = { name: "IMG_1002.heif", type: "" };
    const png = { name: "chart.png", type: "image/png" };
    const pdf = { name: "brief.pdf", type: "application/pdf" };

    expect(isHeicFile(heic)).toBe(true);
    expect(isHeicFile(heifNoType)).toBe(true);
    expect(isHeicFile(png)).toBe(false);
    expect(isHeicFile(pdf)).toBe(false);

    expect(drawsPicture(heic.type)).toBe(false);
    expect(drawsPicture(png.type)).toBe(true);

    expect(isPictureAttachment(heic)).toBe(true);
    expect(isPictureAttachment(heifNoType)).toBe(true);
    expect(isPictureAttachment(png)).toBe(true);
    expect(isPictureAttachment(pdf)).toBe(false);
  });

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

  it("routes HEIC files to filePicture in viewedPicture even when matched by mediaType", async () => {
    const filePicture = vi.fn(async () => ({
      mediaType: "image/jpeg",
      bytes: new Uint8Array([1, 2, 3]),
    }));
    const fileBytes = vi.fn(async () => new Uint8Array([9, 9, 9]));
    const viewed = viewedPicture(
      { fileBytes, filePicture },
      { id: "heic-1", name: "photo-upload", mediaType: "image/heic" },
    );
    await viewed.read();
    expect(filePicture).toHaveBeenCalledWith("heic-1");
    expect(viewed.original).toBeDefined();
    await viewed.original?.();
    expect(fileBytes).toHaveBeenCalledWith("heic-1");
  });
});
