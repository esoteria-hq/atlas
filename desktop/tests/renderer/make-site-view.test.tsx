// A project's site view (FIX-SPEC-CODING-1 C1-R6 as amended by C2 and C3): one arrangement at every
// width, no cover without a picture but the tile's summary, its state under its name in words only,
// finished states stepped back; its changes
// newest first, each in the concept's words, `N files changed` only when the job reports them, time worked only on a job under way, a
// row opening the job's own work, Escape back to the tile, no key that accepts, publishes, undoes,
// merges or deploys; and on Make, the box's key names the project and its words go to the newest
// job's chat.
import { act, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { CodingJobCard } from "../../src/contract/generated";
import { SiteView } from "../../src/renderer/app/make/sites";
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

describe("the site view", () => {
  it("lists its changes newest first, each in the concept's words", async () => {
    acrossChats(JOBS);
    drawSites(<SiteView site="Quote builder" onClose={() => {}} />);
    await waitFor(() => expect(rows()).toHaveLength(6));
    expect(rows().map((r) => r.getAttribute("data-change"))).toEqual([
      "new",
      "set-aside",
      "stopped",
      "failed",
      "ready",
      "old",
    ]);
    const said = (id: string) =>
      document.querySelector(`[data-change="${id}"] button`)?.getAttribute("aria-description");
    expect(said("new")).toBe("Atlas is on it. · 12 min");
    expect(said("set-aside")).toBe("Set aside, 4 files changed");
    expect(said("stopped")).toBe("Stopped");
    expect(said("failed")).toBe("Atlas couldn't finish this.");
    expect(said("ready")).toBe("Ready for your yes, 1 file changed");
    expect(said("old")).toBe("Accepted");
    expect(screen.getByRole("heading", { name: "Quote builder" })).toBeVisible();
  });

  it("from 640 px of column, sets the name and its state at the right of the picture and Changes under both", async () => {
    acrossChats(WITH_PICTURE);
    drawSites(<SiteView site="Quote builder" onClose={() => {}} />);
    await waitFor(() => expect(document.querySelector("[data-site-view-picture]")).not.toBeNull());
    const head = document.querySelector("[data-site-view-head]");
    const grid = head?.parentElement;
    expect(grid?.className).toContain("@min-[640px]:grid-cols-[auto_minmax(0,1fr)]");
    expect(grid?.className).toContain("items-start");
    expect(grid?.children).toHaveLength(3);
    expect(grid?.children[0]).toHaveAttribute("data-site-view-picture");
    expect(grid?.children[1]).toBe(head);
    expect(head?.children[0]).toHaveAttribute("data-site-view-name");
    expect(head?.children[1]).toHaveAttribute("data-site-view-state");
    const changes = grid?.children[2];
    expect(changes).toHaveAttribute("aria-label", "Changes");
    expect(changes?.className).toContain("@min-[640px]:col-span-2");
  });

  it("has one arrangement at every width: no two-column form for a wide window (C2 line 7)", async () => {
    acrossChats(WITH_PICTURE);
    const { container } = drawSites(<SiteView site="Quote builder" onClose={() => {}} />);
    await waitFor(() => expect(document.querySelector("[data-site-view-picture]")).not.toBeNull());
    const classes = [...container.querySelectorAll("[class]")].map((el) => el.className).join(" ");
    expect(classes).not.toMatch(/min-\[(1000|1440)px\]|max-\[(1000|1440)px\]|46%/);
    expect(classes.match(/grid-cols-/g)).toHaveLength(1);
  });

  it("draws no cover with no picture: the glyph before the name on its line, then the state, then Changes (C2 line 8)", async () => {
    acrossChats([card("fresh", { state: "starting", started_at: NOW / 1000 - 20 })]);
    const { container } = drawSites(<SiteView site="Quote builder" onClose={() => {}} />);
    const glyph = await waitFor(() => {
      const found = document.querySelector("[data-site-view] [data-site-glyph]");
      if (!found) throw new Error("no glyph yet");
      return found;
    });
    expect(glyph.querySelector('svg[data-icon="browser"]')).toHaveAttribute("width", "28");
    const line = glyph.parentElement;
    expect(line).toHaveAttribute("data-site-view-name-line");
    expect(line?.children[0]).toBe(glyph);
    expect(line?.children[1]).toHaveAttribute("data-site-view-name");
    const head = line?.parentElement;
    expect(head?.children[1]).toHaveAttribute("data-site-view-state");
    expect(head?.nextElementSibling).toHaveAttribute("aria-label", "Changes");
    // No empty box, and nothing at the picture's size.
    expect(container.querySelector("[data-site-view-picture]")).toBeNull();
    expect(container.querySelector('[class*="aspect-"]')).toBeNull();
    expect(container.querySelector('[class*="h-[min(240px"]')).toBeNull();
  });

  it("draws a picture that cannot be read as a site with none, never an empty box", async () => {
    acrossChats(WITH_PICTURE);
    const { container } = drawSites(<SiteView site="Quote builder" onClose={() => {}} />, {
      sources: pictureSources(false).sources,
    });
    await waitFor(() =>
      expect(
        container.querySelector("[data-site-view-name-line] [data-site-glyph]"),
      ).not.toBeNull(),
    );
    expect(container.querySelector("[data-site-view-picture]")).toBeNull();
    expect(container.querySelector('[class*="aspect-"]')).toBeNull();
  });

  it("says the site's state under its name in its tile's words, at the app's sub-line size and 4 px under it, and nothing when there is nothing to say (C3-1)", async () => {
    const state = () => document.querySelector("[data-site-view-head] [data-site-view-state]");
    acrossChats([card("r", { pull_request: { url: "https://example.invalid/1", state: "open" } })]);
    const first = drawSites(<SiteView site="Quote builder" onClose={() => {}} />);
    await waitFor(() => expect(rows()).toHaveLength(1));
    expect(state()).toHaveTextContent(/^Ready for your yes$/);
    expect(state()?.classList).toContain("text-meta");
    expect(state()?.classList).toContain("font-medium");
    expect(state()?.classList).toContain("text-ink");
    expect(state()?.parentElement?.classList).toContain("gap-1");
    first.unmount();

    acrossChats([card("f", { state: "failed" })]);
    const second = drawSites(<SiteView site="Quote builder" onClose={() => {}} />);
    await waitFor(() => expect(rows()).toHaveLength(1));
    expect(state()).toHaveTextContent(/^Atlas couldn't finish this\.$/);
    expect(state()?.classList).toContain("text-meta");
    expect(state()?.classList).toContain("text-ink-3");
    expect(state()?.classList).not.toContain("font-medium");
    second.unmount();

    acrossChats([card("d")]);
    drawSites(<SiteView site="Quote builder" onClose={() => {}} />);
    await waitFor(() => expect(rows()).toHaveLength(1));
    expect(document.querySelector("[data-site-view-state]")).toBeNull();
  });

  it("holds exactly one orb while a job is under way, inside that job's row; the state under the name is words only (C3-1)", async () => {
    acrossChats(JOBS);
    const { container } = drawSites(<SiteView site="Quote builder" onClose={() => {}} />);
    await waitFor(() => expect(rows()).toHaveLength(6));
    const state = container.querySelector("[data-site-view-head] [data-site-view-state]");
    expect(state).toHaveTextContent(/^Atlas is on it\.$/);
    expect(state?.classList).toContain("text-ink-3");
    expect(state?.querySelector("canvas, [data-orb]")).toBeNull();
    const orbs = container.querySelectorAll("canvas, [data-orb]");
    expect(orbs).toHaveLength(1);
    expect(orbs[0]?.closest("[data-change]")).toHaveAttribute("data-change", "new");
  });

  it("with no picture, puts the summary its tile shows between the head and Changes, held to the rows and cut at three lines (C3-2)", async () => {
    acrossChats([card("d", { state: "done" })]);
    const { container, reads } = drawSites(<SiteView site="Quote builder" onClose={() => {}} />, {
      summaries: { d: "A quote page that adds up line items and shows the total." },
    });
    const summary = await waitFor(() => {
      const found = container.querySelector("[data-site-view-summary]");
      if (!found) throw new Error("no summary yet");
      return found;
    });
    expect(reads).toContain("coding_job.work:d");
    expect(summary).toHaveTextContent("A quote page that adds up line items and shows the total.");
    for (const name of ["text-body", "text-ink-2", "max-w-[760px]", "line-clamp-3"])
      expect(summary.classList).toContain(name);
    expect(summary.previousElementSibling).toHaveAttribute("data-site-view-head");
    expect(summary.nextElementSibling).toHaveAttribute("aria-label", "Changes");
    // A child of the same column, at its own gap; no box, no label, no inset.
    expect(summary.parentElement?.classList).toContain("gap-4");
    expect(summary.children).toHaveLength(0);
    expect(summary.className).not.toMatch(/(^|\s)(shadow|rounded|bg-|p-\d|px-|py-)/);
    expect(container.querySelector("[data-site-view-picture]")).toBeNull();
    expect(container.querySelector('[class*="aspect-"]')).toBeNull();
    expect(container.querySelector('[class*="h-[min(240px"]')).toBeNull();
    // The summary ends where the rows end.
    const list = container.querySelector('[aria-label="Changes"] ul');
    expect(list?.classList).toContain("max-w-[760px]");
  });

  it("with no picture and no summary, draws the glyph, the name, the state and Changes only (C3-2)", async () => {
    acrossChats([card("f", { state: "failed" })]);
    const { container } = drawSites(<SiteView site="Quote builder" onClose={() => {}} />);
    await waitFor(() => expect(rows()).toHaveLength(1));
    const head = container.querySelector("[data-site-view-head]");
    expect(head?.parentElement?.children).toHaveLength(2);
    expect(head?.nextElementSibling).toHaveAttribute("aria-label", "Changes");
    expect(head?.querySelector("[data-site-view-name-line] [data-site-glyph]")).not.toBeNull();
    expect(head?.querySelector("[data-site-view-state]")).not.toBeNull();
    expect(container.querySelector("[data-site-view-summary]")).toBeNull();
  });

  it("draws no summary when a finished job's summary cannot be read (C3-2)", async () => {
    acrossChats([card("d", { state: "done" })]);
    const { container, reads } = drawSites(<SiteView site="Quote builder" onClose={() => {}} />);
    await waitFor(() => expect(reads).toContain("coding_job.work:d"));
    await new Promise((done) => setTimeout(done, 20));
    expect(container.querySelector("[data-site-view-summary]")).toBeNull();
  });

  it("draws no summary when the site has a picture (C3-2)", async () => {
    acrossChats([
      card("done-before", { started_at: NOW / 1000 - 7200 }),
      ...WITH_PICTURE.map((job) => ({ ...job, state: "done" as const })),
    ]);
    const { container, reads } = drawSites(<SiteView site="Quote builder" onClose={() => {}} />, {
      summaries: { shot: "A summary.", "done-before": "Another summary." },
    });
    await waitFor(() => expect(container.querySelector("[data-site-view-picture]")).not.toBeNull());
    await new Promise((done) => setTimeout(done, 20));
    expect(container.querySelector("[data-site-view-summary]")).toBeNull();
    expect(reads.filter((read) => read.startsWith("coding_job.work"))).toEqual([]);
  });

  it("steps finished states back to the ink of N files changed; the two that need him stay in the first (C2 line 5)", async () => {
    acrossChats([...JOBS, card("done", { started_at: NOW / 1000 - 9000 })]);
    drawSites(<SiteView site="Quote builder" onClose={() => {}} />);
    await waitFor(() => expect(rows()).toHaveLength(7));
    const ink = (id: string) => {
      const said = document.querySelector(`[data-change="${id}"] [data-change-state]`);
      if (said?.classList.contains("text-ink-3")) return "ink-3";
      return said?.classList.contains("text-ink") ? "ink" : null;
    };
    const filesInk = [...document.querySelectorAll("[data-change] button span")].find((s) =>
      /files? changed/.test(s.textContent ?? ""),
    );
    expect(filesInk?.classList).toContain("text-ink-3");
    expect(ink("old")).toBe("ink-3");
    expect(ink("set-aside")).toBe("ink-3");
    expect(ink("done")).toBe("ink-3");
    expect(ink("stopped")).toBe("ink-3");
    expect(ink("ready")).toBe("ink");
    expect(ink("failed")).toBe("ink");
  });

  it("sets Ready for your yes medium in a row; the rest of the states stay regular (C3-3)", async () => {
    acrossChats([...JOBS, card("done", { started_at: NOW / 1000 - 9000 })]);
    drawSites(<SiteView site="Quote builder" onClose={() => {}} />);
    await waitFor(() => expect(rows()).toHaveLength(7));
    const medium = (id: string) =>
      document
        .querySelector(`[data-change="${id}"] [data-change-state]`)
        ?.classList.contains("font-medium");
    expect(medium("ready")).toBe(true);
    for (const id of ["failed", "old", "set-aside", "done", "stopped"])
      expect(medium(id)).toBe(false);
  });

  it("says time worked and wears the orb only on a job under way", async () => {
    acrossChats(JOBS);
    drawSites(<SiteView site="Quote builder" onClose={() => {}} />);
    await waitFor(() => expect(rows()).toHaveLength(6));
    const working = rows().filter((r) => r.querySelector("[data-change-working]"));
    expect(working.map((r) => r.getAttribute("data-change"))).toEqual(["new"]);
    expect(rows()[0]).toHaveTextContent(/12 min/);
    for (const row of rows().slice(1)) expect(row).not.toHaveTextContent(/\bmin\b/);
  });

  it("puts the count, then the state, at the right of every row (Fable's look, item 2)", async () => {
    acrossChats([
      ...JOBS,
      card("busy", {
        started_at: NOW / 1000 - 300,
        state: "working",
        changes: { added: 1, removed: 0, files: 2 },
      }),
    ]);
    drawSites(<SiteView site="Quote builder" onClose={() => {}} />);
    await waitFor(() => expect(rows()).toHaveLength(7));
    for (const row of rows()) {
      const text = row.querySelector("button")?.textContent ?? "";
      const count = text.search(/\d+ files? changed/);
      const state = text.search(
        /Atlas is on it\.|Ready for your yes|Accepted|Set aside|Stopped|Done|Atlas couldn't finish this\./,
      );
      if (count >= 0) expect(count).toBeLessThan(state);
    }
  });

  it("prints no time worked under a minute", async () => {
    acrossChats([card("fresh", { state: "starting", started_at: Date.now() / 1000 - 20 })]);
    drawSites(<SiteView site="Quote builder" onClose={() => {}} />);
    await waitFor(() => expect(rows()).toHaveLength(1));
    expect(rows()[0]?.querySelector("button")).toHaveAttribute(
      "aria-description",
      "Atlas is on it.",
    );
  });

  it("opens a job's own work under its row", async () => {
    const user = userEvent.setup();
    acrossChats(JOBS);
    const { reads } = drawSites(<SiteView site="Quote builder" onClose={() => {}} />);
    await waitFor(() => expect(rows()).toHaveLength(6));
    const button = within(rows()[1] ?? document.body).getByRole("button");
    await user.click(button);
    expect(button).toHaveAttribute("aria-expanded", "true");
    await waitFor(() => expect(reads).toContain("coding_job.work:set-aside"));
    expect(rows()[1]?.querySelector("[data-change-work]")).not.toBeNull();
  });

  it("shows an opened job's work without its head line and its commits (C4-2)", async () => {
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
    await user.click(within(rows()[1] ?? document.body).getByRole("button"));
    const block = await waitFor(() => {
      const found = rows()[1]?.querySelector<HTMLElement>("[data-change-work]");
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
    // A row says a job was accepted; no key accepts anything.
    for (const key of screen.getAllByRole("button"))
      expect(key.getAttribute("aria-label") ?? key.textContent ?? "").not.toMatch(
        /accept|publish|undo|merge|deploy/i,
      );
    expect(document.body.textContent ?? "").not.toMatch(BANNED);
    // A screen reader's user is a user (Fable's ruling 4): every accessible name and description.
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
    // The project's newest job ran in a chat the engine keeps, which the first start opens.
    const jobs: CodingJobCard[] = [];
    const { readCodingJobsAcrossChatsWith } = await import("../../src/renderer/api/coding-jobs");
    readCodingJobsAcrossChatsWith(async () => structuredClone(jobs));
    const window = await openMake(engine);
    await window.user.type(makeBox(), "a banner{Enter}");
    const run = await engine.nextRun();
    run.complete("Here it is.");
    jobs.push(
      card("older", { session_id: "chat-older", started_at: NOW / 1000 - 7200 }),
      card("newest", { session_id: run.sessionId, started_at: NOW / 1000 - 600 }),
    );
    // The jobs are read again when Make is opened after a minute.
    await act(() => vi.advanceTimersByTimeAsync(61_000 + MAKING_EVERY_MS));
    await railTo(window.user, "Home");
    await railTo(window.user, "Make");
    const tile = await screen.findByRole("button", { name: "Quote builder" });
    await window.user.click(tile);
    const box = await screen.findByRole("textbox", { name: "Say what to change" });
    expect(document.querySelector("[data-box-holds]")).toHaveTextContent("Quote builder");
    await window.user.type(box, "a bigger total{Enter}");
    await waitFor(() => expect(sentIn(engine, run.sessionId).at(-1)).toBe("a bigger total"));
    expect(sentIn(engine, "chat-older")).toEqual([]);
    await window.user.keyboard("{Escape}");
    await waitFor(() =>
      expect(document.activeElement).toBe(screen.getByRole("button", { name: "Quote builder" })),
    );
  });

  it("shows the top bar's Back, which returns to the project's tile on Make", async () => {
    acrossChats(JOBS);
    const { user } = await openMake(new FakeEngine());
    // The tile's name carries its newest job's state: "Quote builder, Working".
    const tile = () => screen.getByRole("button", { name: /^Quote builder/ });
    await user.click(await screen.findByRole("button", { name: /^Quote builder/ }));
    await screen.findByRole("textbox", { name: "Say what to change" });
    await waitFor(() => expect(document.title).toBe("Quote builder · Make · Atlas"));
    const bar = screen.getByRole("navigation", { name: "Breadcrumb" });
    await user.click(within(bar).getByRole("button", { name: "Back" }));
    expect(await screen.findByRole("textbox", { name: "Say what to make" })).toBeVisible();
    expect(screen.getByRole("heading", { level: 1, name: "Make" })).toBeVisible();
    await waitFor(() => expect(document.activeElement).toBe(tile()));
    expect(within(bar).queryByRole("button", { name: "Back" })).toBeNull();
  });
});
