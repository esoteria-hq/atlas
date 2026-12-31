// A project's site view.
import { act, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { CodingJobCard } from "../../src/contract/generated";
import { SiteLine, SiteView } from "../../src/renderer/app/make/sites";
import { MAKING_EVERY_MS } from "../../src/renderer/app/make/MakePage";
import { FakeEngine } from "./fake-engine";
import { makeBox, openMake, sentIn } from "./make-world";
import { railTo } from "./open-main-window";
import { acrossChats, BANNED, drawSites, pictureSources } from "./make-sites-fixtures";

const NOW = Date.now();
const card = (id: string, extra: Partial<CodingJobCard> = {}): CodingJobCard => ({
  id,
  session_id: `chat-${id}`,
  title: `Asked ${id}`,
  agent: "atlas",
  where: "cloud_computer",
  project: "Quote builder",
  state: "done",
  started_at: NOW / 1000 - 3600,
  ...extra,
});

const JOBS = [
  card("old", {
    started_at: NOW / 1000 - 7200,
    pull_request: { url: "https://example.invalid/1", state: "merged" },
  }),
  card("ready", {
    started_at: NOW / 1000 - 5400,
    pull_request: { url: "https://example.invalid/2", state: "open" },
    changes: { added: 3, removed: 1, files: 1 },
  }),
  card("failed", { started_at: NOW / 1000 - 3600, state: "failed" }),
  card("stopped", { started_at: NOW / 1000 - 1800, state: "stopped" }),
  card("set-aside", {
    started_at: NOW / 1000 - 1200,
    pull_request: { url: "https://example.invalid/3", state: "closed" },
    changes: { added: 9, removed: 2, files: 4 },
  }),
  card("new", { started_at: NOW / 1000 - 12 * 60, state: "working" }),
];

const WITH_PICTURE = [
  card("shot", {
    pull_request: { url: "https://example.invalid/4", state: "open" },
    artifacts: [{ name: "q.png", kind: "image", bytes: 4, path: "/q.png", file_id: "pic-1" }],
  }),
];

afterEach(() => {
  acrossChats(null);
  vi.useRealTimers();
});

const rows = () => [...document.querySelectorAll<HTMLElement>("[data-change]")];

const group = (name: string) => screen.getByRole("region", { name });

describe("the site view", () => {
  it("stands its changes by whose move they are, each in the concept's words", async () => {
    acrossChats(JOBS);
    drawSites(<SiteView site="Quote builder" onClose={() => {}} />);
    await waitFor(() => expect(rows()).toHaveLength(6));
    const inGroup = (name: string) =>
      [...group(name).querySelectorAll("[data-change]")].map((r) => r.getAttribute("data-change"));
    expect(inGroup("Ready for your yes")).toEqual(["ready"]);
    expect(inGroup("Under way")).toEqual(["new"]);
    expect(inGroup("Changes")).toEqual(["set-aside", "stopped", "failed", "old"]);
    const said = (id: string) =>
      document.querySelector(`[data-change="${id}"]`)?.getAttribute("aria-description");
    expect(said("new")).toBe("Atlas is on it. · 12 min");
    expect(said("set-aside")).toBe("Set aside · 4 files changed · 20 minutes ago");
    expect(said("stopped")).toBe("Stopped · 30 minutes ago");
    expect(said("failed")).toBe("Atlas couldn't finish this. · 1 hour ago");
    expect(said("ready")).toBe("Ready for your yes · 1 file changed · 1 hour ago");
    expect(said("old")).toBe("Accepted · 2 hours ago");
  });

  it("stands its newest picture first, in its window", async () => {
    acrossChats(WITH_PICTURE);
    const { container } = drawSites(<SiteView site="Quote builder" onClose={() => {}} />);
    await waitFor(() => expect(container.querySelector("[data-site-picture]")).not.toBeNull());
    expect(group("Now").querySelector("[data-shape=window]")).toHaveAttribute("data-leaf", "shot");
  });

  it("with no picture, or one that cannot be read, sets its own name in its window", async () => {
    acrossChats([card("a")]);
    const bare = drawSites(<SiteView site="Quote builder" onClose={() => {}} />);
    await waitFor(() =>
      expect(bare.container.querySelector("[data-app-cover]")).toHaveTextContent("Quote builder"),
    );
    bare.unmount();
    acrossChats(WITH_PICTURE);
    const { container } = drawSites(<SiteView site="Quote builder" onClose={() => {}} />, {
      sources: pictureSources(false).sources,
    });
    await waitFor(() =>
      expect(container.querySelector("[data-app-cover]")).toHaveTextContent("Quote builder"),
    );
    expect(container.querySelector("img")).toBeNull();
  });

  it("says what its newest finished job said under its window, and nothing where that can't be read", async () => {
    acrossChats([card("a")]);
    const read = drawSites(<SiteView site="Quote builder" onClose={() => {}} />, {
      summaries: { a: "A quote page that adds up line items and shows the total." },
    });
    await waitFor(() =>
      expect(read.container.querySelector("[data-site-view-summary]")).toHaveTextContent(
        "A quote page that adds up line items",
      ),
    );
    read.unmount();
    const refused = drawSites(<SiteView site="Quote builder" onClose={() => {}} />, {
      summaries: { a: "Never shown." },
      work: { refused: ["a"] },
    });
    await waitFor(() => expect(rows()).toHaveLength(1));
    await new Promise((done) => setTimeout(done, 20));
    expect(refused.container.querySelector("[data-site-view-summary]")).toBeNull();
  });

  it("says how the work on it stands and when it changed, for the line under its title", async () => {
    const line = (jobs: CodingJobCard[]) => {
      const drawn = drawSites(<SiteLine project={{ name: "Quote builder", jobs }} />);
      const text = drawn.container.textContent;
      drawn.unmount();
      return text;
    };
    expect(line([card("a", { state: "working", started_at: NOW / 1000 - 600 })])).toBe(
      "Atlas is on it. Last changed 10 minutes ago",
    );
    expect(line([card("a", { state: "failed" })])).toMatch(/^Atlas couldn't finish this\. Last/);
    expect(line([card("a")])).toBe("Last changed 1 hour ago");
  });

  it("wears the dots only on a job under way, and says no time worked under a minute", async () => {
    acrossChats([
      ...JOBS,
      card("fresh", { state: "starting", started_at: Date.now() / 1000 - 20 }),
    ]);
    drawSites(<SiteView site="Quote builder" onClose={() => {}} />);
    await waitFor(() => expect(rows()).toHaveLength(7));
    const working = rows().filter((r) => r.querySelector("[data-change-working]"));
    expect(working.map((r) => r.getAttribute("data-change"))).toEqual(["fresh", "new"]);
    expect(working[0]?.getAttribute("aria-description")).not.toMatch(/\bmin\b/);
  });

  it("opens a job's own work over the page, and Escape gives the focus back to its card", async () => {
    const user = userEvent.setup();
    acrossChats(JOBS);
    let closed = 0;
    const { reads } = drawSites(<SiteView site="Quote builder" onClose={() => (closed += 1)} />);
    const change = await screen.findByRole("button", { name: "Asked set-aside" });
    await user.click(change);
    const up = await screen.findByRole("dialog", { name: "Asked set-aside" });
    await waitFor(() => expect(reads).toContain("coding_job.work:set-aside"));
    expect(up.querySelector("[data-change-work]")).not.toBeNull();
    await user.keyboard("{Escape}");
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(change).toHaveFocus();
    expect(closed).toBe(0);
  });

  it("shows an opened job's work without its head line and its commits", async () => {
    const user = userEvent.setup();
    acrossChats(JOBS);
    drawSites(<SiteView site="Quote builder" onClose={() => {}} />, {
      work: {
        works: {
          "set-aside": {
            card: { agent: "claude_code", state: "done" },
            commits: ["x"],
            entries: [
              { role: "user", text: "Add a total under the lines." },
              {
                role: "assistant",
                text: "The total now sits under the last line.",
                steps: [{ tool: "edit", status: "completed", title: "quote.tsx" }],
              },
            ],
          },
        },
      },
    });
    await waitFor(() => expect(rows()).toHaveLength(6));
    await user.click(screen.getByRole("button", { name: "Asked set-aside" }));
    const block = await waitFor(() => {
      const found = document.querySelector<HTMLElement>("[data-change-work]");
      if (!found?.querySelector('[aria-label="Its work"] li')) throw new Error("no work yet");
      return found;
    });
    expect(within(block).getByText("Add a total under the lines.")).toBeVisible();
    expect(within(block).getByText("The total now sits under the last line.")).toBeVisible();
    expect(within(block).getByText("quote.tsx")).toBeVisible();
    expect(block.textContent).not.toContain("claude_code");
    expect(block.textContent).not.toContain("Its commits");
    expect(within(block).queryByRole("status")).toBeNull();
    expect(block.querySelector("header")).toBeNull();
  });

  it("returns on Escape, and has no key that accepts, publishes, undoes, merges or deploys", async () => {
    const user = userEvent.setup();
    acrossChats(JOBS);
    let closed = 0;
    drawSites(<SiteView site="Quote builder" onClose={() => (closed += 1)} />);
    await waitFor(() => expect(rows()).toHaveLength(6));
    for (const key of screen.getAllByRole("button"))
      expect(key.getAttribute("aria-label") ?? key.textContent ?? "").not.toMatch(
        /accept|publish|undo|merge|deploy/i,
      );
    expect(document.body.textContent ?? "").not.toMatch(BANNED);
    for (const el of document.querySelectorAll("[aria-label], [aria-description]"))
      expect(
        `${el.getAttribute("aria-label") ?? ""} ${el.getAttribute("aria-description") ?? ""}`,
      ).not.toMatch(BANNED);
    await user.keyboard("{Escape}");
    expect(closed).toBe(1);
  });

  it("draws nothing for a project the read does not hold", async () => {
    acrossChats(JOBS);
    const { container } = drawSites(<SiteView site="Not one" onClose={() => {}} />);
    await new Promise((done) => setTimeout(done, 20));
    expect(container).toBeEmptyDOMElement();
  });
});

describe("Make with a site open", () => {
  it("names the project in the box's key, and sends its words to the newest job's chat", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const engine = new FakeEngine();
    const jobs: CodingJobCard[] = [];
    const { readCodingJobsAcrossChatsWith } = await import("../../src/renderer/api/coding-jobs");
    readCodingJobsAcrossChatsWith(async () => structuredClone(jobs));
    const window = await openMake(engine);
    await window.user.type(makeBox(), "a banner{Enter}");
    const run = await engine.nextRun();
    run.complete("Here it is.");
    jobs.push(
      card("older", { session_id: "chat-older", started_at: NOW / 1000 - 7200 }),
      card("newest", {
        session_id: run.sessionId,
        started_at: NOW / 1000 - 600,
        state: "working",
      }),
    );
    await act(() => vi.advanceTimersByTimeAsync(61_000 + MAKING_EVERY_MS));
    await railTo(window.user, "Home");
    await railTo(window.user, "Make");
    const tile = await screen.findByRole("button", { name: /^Quote builder/ });
    await window.user.click(tile);
    const box = await screen.findByRole("textbox", { name: "Say what to change" });
    expect(document.querySelector("[data-box-holds]")).toHaveTextContent("Quote builder");
    await window.user.type(box, "a bigger total{Enter}");
    await waitFor(() => expect(sentIn(engine, run.sessionId).at(-1)).toBe("a bigger total"));
    expect(sentIn(engine, "chat-older")).toEqual([]);
    await window.user.keyboard("{Escape}");
    await waitFor(() =>
      expect(document.activeElement).toBe(screen.getByRole("button", { name: /^Quote builder/ })),
    );
  });

  it("shows the top bar's Back, which returns to the project's tile on Make", async () => {
    acrossChats(JOBS);
    const { user } = await openMake(new FakeEngine());
    const tile = () => screen.getByRole("button", { name: /^Quote builder/ });
    await user.click(await screen.findByRole("button", { name: /^Quote builder/ }));
    await screen.findByRole("textbox", { name: "Say what to change" });
    await waitFor(() => expect(document.title).toBe("Quote builder · Make · Atlas"));
    const bar = screen.getByRole("navigation", { name: "Breadcrumb" });
    await user.click(within(bar).getByRole("button", { name: "Back" }));
    expect(await screen.findByRole("textbox", { name: "Say what to make" })).toBeVisible();
    expect(screen.getByRole("heading", { level: 1, name: "Make" })).toBeVisible();
    await waitFor(() => expect(document.activeElement).toBe(tile()));
  });
});
