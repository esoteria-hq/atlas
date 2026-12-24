// Shared-screen visuals in meeting write-ups: parsing, inline/compact cards, modal, and RPC wiring.
import { screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { MeetingVisualImage, WriteUpVisual } from "../../src/renderer/api/meeting";
import { liveMeetingSources } from "../../src/renderer/api/live-meetings";
import {
  formatVisualTime,
  parseSummaryBlocks,
  quoteNearVisual,
} from "../../src/renderer/app/meeting/meeting-visuals";
import { EngineClient } from "../../src/shared/engine-client";
import { FakeEngine } from "./fake-engine";
import { NOW, acmeWith, openAcme } from "./meeting-world";

const SAMPLE_PNG_B64 =
  "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=";
const SAMPLE_DATA_URL = `data:image/png;base64,${SAMPLE_PNG_B64}`;

const VISUAL_ONE: WriteUpVisual = {
  tag: "S1",
  atSec: 192,
  caption: "Q3 pipeline chart",
  mediaType: "image/png",
  width: 1280,
  height: 720,
};

const VISUAL_TWO: WriteUpVisual = {
  tag: "S2",
  atSec: 754,
  caption: "Renewal pricing tiers",
  mediaType: "image/jpeg",
  width: 1280,
  height: 720,
};

const VISUAL_THREE: WriteUpVisual = {
  tag: "S3",
  atSec: 960,
  caption: "Migration rollout timeline",
  mediaType: "image/webp",
  width: 1280,
  height: 720,
};

function imageFor(visual: WriteUpVisual, dataUrl = SAMPLE_DATA_URL): MeetingVisualImage {
  return {
    tag: visual.tag,
    atSec: visual.atSec,
    caption: visual.caption,
    mediaType: visual.mediaType,
    dataUrl,
    width: visual.width,
    height: visual.height,
  };
}

describe("meeting-visuals pure helpers", () => {
  it("formats timestamps in MM:SS and clamps invalid values", () => {
    expect(formatVisualTime(0)).toBe("00:00");
    expect(formatVisualTime(5)).toBe("00:05");
    expect(formatVisualTime(65)).toBe("01:05");
    expect(formatVisualTime(754)).toBe("12:34");
    expect(formatVisualTime(3661)).toBe("61:01");
    expect(formatVisualTime(-12)).toBe("00:00");
    expect(formatVisualTime(Number.NaN)).toBe("00:00");
  });

  it("parses and strips [screen ...] tags cleanly and resolves matched visuals", () => {
    const summary = [
      "- Priya walked through the pipeline chart [screen S1 at 03:12 - Q3 pipeline chart].",
      "- Engineering flagged a two-week slip on billing.",
      "- Finance shared the updated tiers [screen S2 - Renewal pricing tiers]",
      "- Also referenced an unkept screen [screen S99].",
    ].join("\n");

    const parsed = parseSummaryBlocks(summary, [VISUAL_ONE, VISUAL_TWO, VISUAL_THREE]);

    expect(parsed.hasVisualTags).toBe(true);
    expect(parsed.blocks).toHaveLength(3);
    expect(parsed.blocks[0]).toEqual({
      text: "- Priya walked through the pipeline chart.",
      visuals: [VISUAL_ONE],
    });
    expect(parsed.blocks[1]).toEqual({
      text: [
        "- Engineering flagged a two-week slip on billing.",
        "- Finance shared the updated tiers",
      ].join("\n"),
      visuals: [VISUAL_TWO],
    });
    expect(parsed.blocks[2]).toEqual({
      text: "- Also referenced an unkept screen.",
      visuals: [],
    });
    for (const block of parsed.blocks) {
      expect(block.text).not.toMatch(/\[screen/i);
    }
    expect(parsed.unreferenced).toEqual([VISUAL_THREE]);
  });

  it("passes plain summaries through cleanly when visuals are empty", () => {
    const summary = "Priya takes the multi-year renewal to the board.";
    const parsed = parseSummaryBlocks(summary, []);
    expect(parsed.hasVisualTags).toBe(false);
    expect(parsed.blocks).toEqual([{ text: summary, visuals: [] }]);
    expect(parsed.unreferenced).toEqual([]);
  });

  it("finds the closest spoken transcript turn within 45 seconds", () => {
    const turns = [
      { atSec: null, speaker: "Priya Shah", text: "Unstamped remark." },
      { atSec: 120, speaker: "Priya Shah", text: "Too early for the chart." },
      { atSec: 170, speaker: "Priya Shah", text: "   " },
      { atSec: 185, speaker: "Priya Shah", text: "Pipeline grew eighteen percent this quarter." },
      { atSec: 215, speaker: "Marcus Lee", text: "That matches our forecast." },
    ];

    expect(quoteNearVisual(turns, 192)).toEqual({
      speaker: "Priya Shah",
      text: "Pipeline grew eighteen percent this quarter.",
      atSec: 185,
    });
    expect(quoteNearVisual(turns, 500)).toBeNull();
  });
});

describe("liveMeetingSources recording.visual RPC", () => {
  it("maps recording write_up.visuals and loads image data URLs via recording.visual", async () => {
    const engine = new FakeEngine();
    engine.calendar.meetings.push({
      id: "m-vis",
      title: "Pipeline review",
      start: "2026-10-08T15:00:00.000Z",
      end: "2026-10-08T15:45:00.000Z",
      attendees: ["Priya Shah"],
      brief_state: "absent",
      write_up_state: "ready",
      transcript_state: "ready",
    });
    engine.calendar.records.set("m-vis", {
      id: "rec-vis",
      meeting_id: "m-vis",
      title: "Pipeline review",
      started_at: "2026-10-08T15:00:00.000Z",
      ended_at: "2026-10-08T15:45:00.000Z",
      state: "ready",
      turns: [],
      write_up: {
        write_up_id: "wu-1",
        summary: "- Reviewed Q3 pipeline [screen S1 at 03:12 - Q3 pipeline chart].",
        decisions: [],
        risks: [],
        promises: [],
        unbacked: [],
        visuals: [
          {
            tag: "S1",
            at_sec: 192,
            caption: "Q3 pipeline chart",
            media_type: "image/png",
            width: 1280,
            height: 720,
          },
        ],
      },
    });
    engine.calendar.visuals.set("rec-vis:S1", {
      tag: "S1",
      at_sec: 192,
      caption: "Q3 pipeline chart",
      media_type: "image/png",
      data: SAMPLE_PNG_B64,
      width: 1280,
      height: 720,
    });

    const Socket = engine.WebSocket;
    const client = new EngineClient({
      address: async () => ({ url: "ws://fake/ws", token: "test" }),
      openSocket: (url, protocols) => new Socket(url, protocols),
    });
    client.start();
    try {
      const api = liveMeetingSources(client);
      const view = await api.meeting("m-vis");
      expect(view?.record?.visuals).toEqual([VISUAL_ONE]);

      const loaded = await api.recordingVisual?.("rec-vis", "S1");
      expect(loaded).toEqual(imageFor(VISUAL_ONE));
    } finally {
      client.close();
    }
  });
});

describe("meeting write-up visuals UI", () => {
  beforeEach(() => {
    vi.useFakeTimers({ toFake: ["Date"] });
    vi.setSystemTime(NOW);
  });
  afterEach(() => vi.useRealTimers());

  it("leaves audio-only meetings untouched with zero extra visual chrome", async () => {
    const meetings = acmeWith({ visuals: [] });
    await openAcme(meetings);

    expect(
      screen.getByText(
        "Priya takes the multi-year renewal to the board if the price is in writing.",
      ),
    ).toBeInTheDocument();
    expect(screen.queryByRole("radiogroup", { name: "Visual display" })).toBeNull();
    expect(screen.queryByRole("button", { name: /Visuals/ })).toBeNull();
    expect(
      within(screen.getByRole("list", { name: "At a glance" })).queryByText(/Visuals/),
    ).toBeNull();
  });

  it("renders inline visuals, toggles compact mode, navigates the modal, and shows nearby quotes", async () => {
    const meetings = acmeWith({
      summary: [
        "- Priya walked through the Q3 pipeline chart [screen S1 at 03:12 - Q3 pipeline chart].",
        "- Finance presented the updated pricing [screen S2 at 12:34 - Renewal pricing tiers].",
      ].join("\n"),
      visuals: [VISUAL_ONE, VISUAL_TWO],
      turns: [
        { atSec: 185, speaker: "Priya Shah", text: "Pipeline grew eighteen percent this quarter." },
        {
          atSec: 740,
          speaker: "Marcus Lee",
          text: "Three-year tiers unlock the fifteen percent cap.",
        },
      ],
    });
    meetings.visuals.set("rec-acme:S1", imageFor(VISUAL_ONE));
    meetings.visuals.set("rec-acme:S2", imageFor(VISUAL_TWO));

    const { user } = await openAcme(meetings);

    expect(
      within(screen.getByRole("list", { name: "At a glance" })).getByText("Visuals · 2"),
    ).toBeInTheDocument();

    expect(screen.getByText("Priya walked through the Q3 pipeline chart.")).toBeInTheDocument();
    expect(screen.getByText("Finance presented the updated pricing.")).toBeInTheDocument();
    expect(screen.queryByText(/\[screen/i)).toBeNull();

    const firstImg = await screen.findByRole("img", { name: "Q3 pipeline chart" });
    expect(firstImg).toHaveAttribute("src", SAMPLE_DATA_URL);
    expect(await screen.findByRole("img", { name: "Renewal pricing tiers" })).toHaveAttribute(
      "src",
      SAMPLE_DATA_URL,
    );
    expect(screen.getByText("03:12")).toBeInTheDocument();
    expect(screen.getByText("12:34")).toBeInTheDocument();

    const switcher = screen.getByRole("radiogroup", { name: "Visual display" });
    await user.click(within(switcher).getByRole("radio", { name: "Compact" }));
    expect(screen.queryByRole("img", { name: "Q3 pipeline chart" })).toBeNull();
    expect(screen.getByRole("button", { name: "View Q3 pipeline chart at 03:12" })).toBeVisible();

    await user.click(within(switcher).getByRole("radio", { name: "Inline" }));
    expect(await screen.findByRole("img", { name: "Q3 pipeline chart" })).toBeVisible();

    await user.click(screen.getByRole("button", { name: "View Q3 pipeline chart full screen" }));
    const dialog = await screen.findByRole("dialog", { name: "Q3 pipeline chart" });
    expect(within(dialog).getByText(/Captured at/)).toHaveTextContent(
      "Captured at 03:12 · Visual 1 of 2",
    );
    expect(
      within(dialog).getByText("“Pipeline grew eighteen percent this quarter.”"),
    ).toBeInTheDocument();
    expect(within(dialog).getByRole("button", { name: "Previous" })).toBeDisabled();
    expect(within(dialog).getByRole("button", { name: "Next" })).toBeEnabled();

    await user.click(within(dialog).getByRole("button", { name: "Next" }));
    expect(
      await screen.findByRole("dialog", { name: "Renewal pricing tiers" }),
    ).toBeInTheDocument();
    expect(within(dialog).getByText(/Captured at/)).toHaveTextContent(
      "Captured at 12:34 · Visual 2 of 2",
    );
    expect(
      within(dialog).getByText("“Three-year tiers unlock the fifteen percent cap.”"),
    ).toBeInTheDocument();
    expect(within(dialog).getByRole("button", { name: "Previous" })).toBeEnabled();
    expect(within(dialog).getByRole("button", { name: "Next" })).toBeDisabled();

    await user.click(within(dialog).getByRole("button", { name: "Previous" }));
    expect(await screen.findByRole("dialog", { name: "Q3 pipeline chart" })).toBeInTheDocument();

    await user.click(within(dialog).getByRole("button", { name: "Done" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());

    await user.click(screen.getByRole("button", { name: "Visuals · 2" }));
    expect(await screen.findByRole("dialog", { name: "Q3 pipeline chart" })).toBeInTheDocument();
    await user.keyboard("{Escape}");
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  });

  it("places unreferenced visuals below summary and handles fetch errors calmly", async () => {
    const meetings = acmeWith({
      summary: "Priya reviewed the Q3 renewal terms without inline visual tags.",
      visuals: [VISUAL_ONE],
      turns: [{ atSec: 10, speaker: "Priya Shah", text: "Thanks for joining today." }],
    });

    const { user } = await openAcme(meetings);

    const visualsSection = screen.getByRole("region", { name: "Visuals" });
    expect(
      within(visualsSection).getByRole("heading", { name: "Visuals · 1" }),
    ).toBeInTheDocument();
    expect(
      await within(visualsSection).findByText("Preview unavailable for this visual."),
    ).toBeInTheDocument();

    await user.click(within(visualsSection).getByRole("button", { name: "View full screen" }));
    const dialog = await screen.findByRole("dialog", { name: "Q3 pipeline chart" });
    expect(
      await within(dialog).findByText("Atlas couldn't load this visual right now."),
    ).toBeInTheDocument();
    expect(within(dialog).queryByRole("button", { name: "Next" })).toBeNull();
  });
});
