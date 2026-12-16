// VideoPlayer and MediaPreview: playback speed controls (0.5x to 2x), video lightbox modal,
// and audio playback speed.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { EngineContext } from "../../src/renderer/api/engine-context";
import type { OpenFile } from "../../src/renderer/api/files";
import { filesApi } from "../../src/renderer/api/published-files";
import { MediaPreview } from "../../src/renderer/app/files/MediaPreview";
import { PLAYBACK_SPEEDS, VideoPlayer } from "../../src/renderer/app/files/VideoPlayer";
import { FakeEngine } from "./fake-engine";

afterEach(() => {
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  delete (window as { atlas?: unknown }).atlas;
});

function stubBlobUrls() {
  let count = 0;
  class FakeURL extends URL {
    static override createObjectURL = vi.fn(() => `blob:media-${++count}`);
    static override revokeObjectURL = vi.fn();
  }
  vi.stubGlobal("URL", FakeURL);
}

function renderWithMedia(file: OpenFile) {
  (window as { atlas?: unknown }).atlas = { platform: "darwin" };
  const engine = new FakeEngine();
  const bytes = new Uint8Array([0, 1, 2, 3]);
  filesApi.override(engine as never, { fileBytes: async () => bytes });
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const user = userEvent.setup();
  render(
    <QueryClientProvider client={client}>
      <EngineContext value={engine as never}>
        <MediaPreview file={file} />
      </EngineContext>
    </QueryClientProvider>,
  );
  return { user, engine };
}

describe("VideoPlayer and MediaPreview playback controls", () => {
  it("updates video playbackRate across 0.5x-2x and tracks active aria-pressed state", async () => {
    stubBlobUrls();
    const user = userEvent.setup();
    render(<VideoPlayer name="product-tour.mp4" attach={() => undefined} />);

    const video = screen.getByLabelText("product-tour.mp4") as HTMLVideoElement;
    expect(video.tagName).toBe("VIDEO");
    expect(video).toHaveAttribute("controls");
    expect(video).toHaveAttribute("playsinline");

    const speedGroup = screen.getByRole("group", { name: "Playback speed" });
    const oneX = within(speedGroup).getByRole("button", { name: "1×" });
    expect(oneX).toHaveAttribute("aria-pressed", "true");

    for (const rate of PLAYBACK_SPEEDS) {
      const btn = within(speedGroup).getByRole("button", { name: `${rate}×` });
      await user.click(btn);
      expect(btn).toHaveAttribute("aria-pressed", "true");
      expect(video.playbackRate).toBe(rate);
    }
    expect(oneX).toHaveAttribute("aria-pressed", "false");
  });

  it("opens the video in a theme-matched lightbox modal, preserves time and speed, and closes on Escape", async () => {
    stubBlobUrls();
    const user = userEvent.setup();
    render(<VideoPlayer name="launch-demo.mp4" attach={() => undefined} />);

    const inlineVideo = screen.getByLabelText("launch-demo.mp4") as HTMLVideoElement;
    inlineVideo.currentTime = 14.5;
    const pauseInline = vi.spyOn(inlineVideo, "pause").mockImplementation(() => undefined);

    const speedGroup = screen.getByRole("group", { name: "Playback speed" });
    await user.click(within(speedGroup).getByRole("button", { name: "1.5×" }));
    expect(inlineVideo.playbackRate).toBe(1.5);

    await user.click(screen.getByRole("button", { name: "Open video full screen" }));
    expect(pauseInline).toHaveBeenCalled();

    const dialog = await screen.findByRole("dialog", { name: "launch-demo.mp4" });
    expect(dialog.className).toContain("bg-paper");

    const modalVideo = within(dialog).getByLabelText("launch-demo.mp4") as HTMLVideoElement;
    expect(modalVideo.playbackRate).toBe(1.5);
    expect(modalVideo.currentTime).toBe(14.5);

    const modalSpeedGroup = within(dialog).getByRole("group", { name: "Playback speed" });
    expect(within(modalSpeedGroup).getByRole("button", { name: "1.5×" })).toHaveAttribute(
      "aria-pressed",
      "true",
    );
    await user.click(within(modalSpeedGroup).getByRole("button", { name: "2×" }));
    expect(modalVideo.playbackRate).toBe(2);

    modalVideo.currentTime = 22;
    vi.spyOn(modalVideo, "pause").mockImplementation(() => undefined);

    await user.keyboard("{Escape}");
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());

    expect(inlineVideo.playbackRate).toBe(2);
    expect(inlineVideo.currentTime).toBe(22);
  });

  it("provides playback speed controls for audio previews in MediaPreview", async () => {
    stubBlobUrls();
    const audioFile: OpenFile = {
      id: "aud-preview-1",
      name: "weekly-recap.mp3",
      kind: "audio",
      at: new Date().toISOString(),
      meta: { mediaType: "audio/mpeg" },
    };
    const { user } = renderWithMedia(audioFile);

    const audio = (await screen.findByLabelText("Play weekly-recap.mp3")) as HTMLAudioElement;
    expect(audio.tagName).toBe("AUDIO");
    expect(audio).toHaveAttribute("controls");

    const speedGroup = screen.getByRole("group", { name: "Playback speed" });
    const defaultBtn = within(speedGroup).getByRole("button", { name: "1×" });
    expect(defaultBtn).toHaveAttribute("aria-pressed", "true");

    await user.click(within(speedGroup).getByRole("button", { name: "1.25×" }));
    expect(audio.playbackRate).toBe(1.25);
    expect(within(speedGroup).getByRole("button", { name: "1.25×" })).toHaveAttribute(
      "aria-pressed",
      "true",
    );
  });
});
