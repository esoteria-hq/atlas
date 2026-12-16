// Video and Audio kinds in Make Studio: unlocked selection, options, gallery classification,
// and piece previews.
import { screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { KIND_MARK, KINDS, kindsFor } from "../../src/renderer/app/make/kinds";
import { PIECE_KIND_WORD } from "../../src/renderer/app/make/make-words";
import { filtersFor, pieceKindOf, piecesFrom } from "../../src/renderer/app/make/pieces";
import { FakeEngine } from "./fake-engine";
import { makeBox, openMake, publish, tiles } from "./make-world";

const kindKey = () => screen.getByRole("button", { name: /^What to make: / });

describe("Make video and audio kinds", () => {
  it("unlocks Video and Audio with wave icon and piece labels", () => {
    const video = KINDS.find((kind) => kind.id === "video");
    const audio = KINDS.find((kind) => kind.id === "audio");
    expect(video?.coming).toBeFalsy();
    expect(audio?.coming).toBeFalsy();
    expect(KIND_MARK.video).toBe("play");
    expect(KIND_MARK.audio).toBe("wave");
    expect(PIECE_KIND_WORD.video).toBe("Video");
    expect(PIECE_KIND_WORD.audio).toBe("Audio");
    expect(kindsFor(null).filter((kind) => kind.coming)).toEqual([]);
  });

  it("classifies audio and video files in the gallery and adds their kind filter tabs", () => {
    expect(pieceKindOf({ kind: "video", name: "launch.mp4" })).toBe("video");
    expect(pieceKindOf({ kind: "other", name: "briefing.mp3" })).toBe("audio");
    expect(pieceKindOf({ kind: "other", name: "voiceover.wav" })).toBe("audio");
    expect(pieceKindOf({ kind: "other", name: "memo.m4a" })).toBe("audio");
    expect(pieceKindOf({ kind: "other", name: "clip.ogg" })).toBe("audio");
    expect(pieceKindOf({ kind: "other", name: "studio.flac" })).toBe("audio");
    expect(pieceKindOf({ kind: "other", name: "track.aac" })).toBe("audio");
    expect(pieceKindOf({ kind: "audio" as never, name: "narration.bin" })).toBe("audio");

    const now = Date.now() / 1000;
    const pieces = piecesFrom(
      [
        {
          id: "vid-1",
          task_id: "t1",
          session_id: "s1",
          reply_id: 1,
          kind: "video",
          media_type: "video/mp4",
          name: "launch.mp4",
          size: 5000,
          digest: "d1",
          created_at: now,
        },
        {
          id: "aud-1",
          task_id: "t2",
          session_id: "s2",
          reply_id: 1,
          kind: "other",
          media_type: "audio/mpeg",
          name: "briefing.mp3",
          size: 3000,
          digest: "d2",
          created_at: now - 10,
        },
      ],
      [],
    );
    expect(pieces.map((piece) => piece.kind)).toEqual(["video", "audio"]);
    expect(filtersFor(pieces).map((filter) => filter.label)).toEqual(["All", "Videos", "Audio"]);
  });

  it("lets the user pick Video with aspect ratio and duration and launch a make chat", async () => {
    const engine = new FakeEngine();
    engine.image.chosen = null;
    const { user } = await openMake(engine);

    await user.click(kindKey());
    await user.click(await screen.findByRole("menuitemradio", { name: "Video" }));
    expect(kindKey()).toHaveAccessibleName("What to make: Video");

    expect(screen.queryByRole("region", { name: "Image model setup" })).toBeNull();

    await user.click(screen.getByRole("button", { name: "Video shape: 16:9" }));
    await user.click(await screen.findByRole("menuitemradio", { name: "9:16" }));
    expect(screen.getByRole("button", { name: "Video shape: 9:16" })).toBeVisible();

    await user.click(screen.getByRole("button", { name: "Video length: 5s" }));
    await user.click(await screen.findByRole("menuitemradio", { name: "10s" }));
    expect(screen.getByRole("button", { name: "Video length: 10s" })).toBeVisible();

    await user.type(makeBox(), "a launch teaser{Enter}");
    const run = await engine.nextRun();
    expect(run.prompt).toBe("Make a video (9:16, 10s): a launch teaser");
  });

  it("lets the user pick Audio with voice style and launch a make chat", async () => {
    const engine = new FakeEngine();
    engine.image.chosen = null;
    const { user } = await openMake(engine);

    await user.click(kindKey());
    await user.click(await screen.findByRole("menuitemradio", { name: "Audio" }));
    expect(kindKey()).toHaveAccessibleName("What to make: Audio");

    expect(screen.queryByRole("region", { name: "Image model setup" })).toBeNull();

    await user.click(screen.getByRole("button", { name: "Audio style: Narrator" }));
    await user.click(await screen.findByRole("menuitemradio", { name: "Warm" }));
    expect(screen.getByRole("button", { name: "Audio style: Warm" })).toBeVisible();

    await user.type(makeBox(), "a 30-second briefing{Enter}");
    const run = await engine.nextRun();
    expect(run.prompt).toBe("Make audio (Warm voice): a 30-second briefing");
  });

  it("renders crisp Video and Audio tiles and opens Audio inside MediaPreview", async () => {
    const engine = new FakeEngine();
    publish(engine, {
      name: "demo-reel.mp4",
      kind: "video",
      media_type: "video/mp4",
      created_at: Date.now() / 1000 - 10,
    });
    publish(engine, {
      name: "morning-brief.mp3",
      kind: "other",
      media_type: "audio/mpeg",
      created_at: Date.now() / 1000 - 20,
    });
    const { user } = await openMake(engine);
    await waitFor(() => expect(tiles()).toHaveLength(2));

    expect(tiles()[0]?.querySelector("[data-cover-band]")).toHaveTextContent("Video");
    expect(tiles()[1]?.querySelector("[data-cover-band]")).toHaveTextContent("Audio");

    await user.click(tiles()[1] as HTMLElement);
    const opened = document.querySelector<HTMLElement>("[data-piece-open]");
    expect(opened).not.toBeNull();
    const audioEl = await within(opened as HTMLElement).findByLabelText("Play morning-brief.mp3");
    expect(audioEl.tagName).toBe("AUDIO");
    expect(
      within(opened as HTMLElement).getByRole("group", { name: "Playback speed" }),
    ).toBeVisible();
  });
});
