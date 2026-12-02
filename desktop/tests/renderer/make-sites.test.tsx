// Make's `Sites and apps` (FIX-SPEC-CODING-1 C1-R4, C1-R5; RULINGS-V1-V2 N-5): absent while the jobs
// across chats cannot be read or are refused, one tile a project newest first, one row and `All N`,
// each tile shown as itself (a picture, else its summary, else the `browser` glyph; while its summary
// is unread, the cover's room and nothing in it), its foot's three states word for word, no pause
// mark, no key inside it, and its reads only near view, asked of the shell's `main`.
import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { ArtifactView, CodingJobCard } from "../../src/contract/generated";
import { Gallery } from "../../src/renderer/app/make/Gallery";
import { piecesFrom } from "../../src/renderer/app/make/pieces";
import { SitesShelf } from "../../src/renderer/app/make/sites";
import { footOf, pictureOf, projectsOf } from "../../src/renderer/app/make/sites/sites";
import { sitesFixture } from "../../src/renderer/app/make/sites/sites-fixture";
import { createNavigator } from "../../src/renderer/store/nav";
import {
  acrossChats,
  BANNED,
  drawSites,
  everDrawn,
  gate,
  pictureSources,
} from "./make-sites-fixtures";

const NOW = Date.UTC(2026, 10, 14, 15, 0);
const FIXTURE = sitesFixture(NOW / 1000);
const tiles = () => [...document.querySelectorAll<HTMLElement>("[data-site]")];
const card = (id: string, project: string, extra: Partial<CodingJobCard> = {}): CodingJobCard => ({
  id,
  session_id: `chat-${id}`,
  title: `Job ${id}`,
  agent: "atlas",
  where: "cloud_computer",
  project,
  state: "done",
  started_at: NOW / 1000 - 3600,
  ...extra,
});

afterEach(() => {
  acrossChats(null);
  vi.unstubAllGlobals();
});

describe("the shelf", () => {
  it("draws nothing while the jobs across chats cannot be read (the contract today)", () => {
    acrossChats(null);
    const { container, reads } = drawSites(<SitesShelf now={NOW} />);
    expect(container).toBeEmptyDOMElement();
    expect(reads).toEqual([]);
  });

  it("draws nothing, says nothing and does not retry when the engine refuses", async () => {
    let asked = 0;
    const { readCodingJobsAcrossChatsWith } = await import("../../src/renderer/api/coding-jobs");
    readCodingJobsAcrossChatsWith(async () => {
      asked += 1;
      throw new Error("refused");
    });
    const { container } = drawSites(<SitesShelf now={NOW} />);
    await waitFor(() => expect(asked).toBe(1));
    await new Promise((done) => setTimeout(done, 50));
    expect(container).toBeEmptyDOMElement();
    expect(screen.queryByRole("alert")).toBeNull();
    expect(asked).toBe(1);
  });

  it("draws nothing for an empty list", async () => {
    acrossChats([]);
    const { container } = drawSites(<SitesShelf now={NOW} />);
    await new Promise((done) => setTimeout(done, 20));
    expect(container).toBeEmptyDOMElement();
  });

  it("draws one tile a project, newest first, one row and All N, which Fewer folds", async () => {
    const user = userEvent.setup();
    acrossChats(FIXTURE.cards);
    drawSites(<SitesShelf now={NOW} />, { summaries: FIXTURE.summaries });
    await waitFor(() => expect(tiles()).toHaveLength(4));
    const names = projectsOf(FIXTURE.cards).map((p) => p.name);
    expect(names).toHaveLength(12);
    expect(tiles().map((t) => t.getAttribute("data-site"))).toEqual(names.slice(0, 4));
    expect(screen.getByRole("heading", { name: "Sites and apps" })).toBeVisible();
    await user.click(screen.getByRole("button", { name: "All 12" }));
    expect(tiles()).toHaveLength(12);
    await user.click(screen.getByRole("button", { name: "Fewer" }));
    expect(tiles()).toHaveLength(4);
  });
});

describe("the fixture (Fable's look, item 2)", () => {
  it("leads with one under way, one ready, one done with a picture and one that could not finish", () => {
    const first = projectsOf(FIXTURE.cards).slice(0, 4);
    expect(first.map((p) => footOf(p))).toEqual(["working", "ready", null, "couldNot"]);
    expect(pictureOf(first[2] ?? { name: "", jobs: [] })).not.toBeNull();
  });

  it("never has more than two jobs under way at once", () => {
    const underWay = FIXTURE.cards.filter((c) =>
      ["waiting", "starting", "working"].includes(c.state),
    );
    expect(underWay.length).toBeLessThanOrEqual(2);
    expect(projectsOf(FIXTURE.cards)).toHaveLength(12);
  });
});

describe("a site tile", () => {
  it("says its name at rest on its foot row, with a picture, a summary or the drawing alike", async () => {
    acrossChats(FIXTURE.cards);
    const { container } = drawSites(<SitesShelf now={NOW} />, { summaries: FIXTURE.summaries });
    await waitFor(() => expect(tiles()).toHaveLength(4));
    for (const tile of container.querySelectorAll("[data-site-tile]"))
      expect(tile.querySelector("[data-site-foot-row] [data-site-name]")).toHaveTextContent(
        tile.getAttribute("data-site-tile") ?? "",
      );
  });

  it("keeps its foot on two lines: the name alone at full width, the state under it, level on every tile", async () => {
    acrossChats([
      card("w", "Working one", { state: "working", started_at: NOW / 1000 - 60 }),
      card("d", "Done one"),
    ]);
    const { container } = drawSites(<SitesShelf now={NOW} />);
    await waitFor(() => expect(tiles()).toHaveLength(2));
    for (const tile of container.querySelectorAll("[data-site-tile]")) {
      const row = tile.querySelector("[data-site-foot-row]");
      const lines = row ? [...row.children] : [];
      expect(lines).toHaveLength(2);
      expect(lines[0]).toHaveAttribute("data-site-name");
      expect(lines[0]).toHaveTextContent(tile.getAttribute("data-site-tile") ?? "");
      expect(lines[1]).toHaveAttribute("data-site-state-line");
      expect(lines[1]?.className).toContain("h-[18px]");
    }
    const quiet = container.querySelector('[data-site-tile="Done one"] [data-site-state-line]');
    expect(quiet).toBeEmptyDOMElement();
    const working = container.querySelector(
      '[data-site-tile="Working one"] [data-site-state-line]',
    );
    expect(working?.querySelector("[data-site-foot]")?.className).toContain("text-faint");
  });

  it("leads with the newest picture a job saved", async () => {
    acrossChats([
      card("a", "Quote builder", {
        artifacts: [{ name: "q.png", kind: "image", bytes: 4, path: "/q.png", file_id: "pic-1" }],
      }),
    ]);
    const { container } = drawSites(<SitesShelf now={NOW} />);
    await waitFor(() => expect(container.querySelector("[data-site-picture]")).not.toBeNull());
    expect(container.querySelector("[data-site-picture]")).toHaveAttribute("data-tile-visual");
  });

  it("fills its place with the picture edge to edge, anchored at the top; a piece keeps its fit (C2 line 1)", async () => {
    acrossChats([
      card("a", "Quote builder", {
        artifacts: [{ name: "q.png", kind: "image", bytes: 4, path: "/q.png", file_id: "pic-1" }],
      }),
    ]);
    const { container } = drawSites(<SitesShelf now={NOW} />);
    const picture = await waitFor(() => {
      const found = container.querySelector<HTMLElement>("[data-site-picture]");
      if (!found) throw new Error("no picture yet");
      return found;
    });
    // The picture's box is its place's box: the place's only child, at its full size, with no
    // padding between them; it covers the place from the top and the foot is what is cut.
    const place = picture.parentElement;
    expect(place).toHaveAttribute("data-site-picture-place");
    expect(place?.children).toHaveLength(1);
    expect(place?.className).not.toMatch(/\bp[xytblr]?-/);
    expect(place?.classList).toContain("overflow-hidden");
    expect(picture.classList).toContain("size-full");
    expect(picture.classList).toContain("object-cover");
    expect(picture.classList).toContain("object-top");
    expect(picture.classList).not.toContain("object-contain");
  });

  it("gives way to its cover when the picture cannot be read, never an empty cell", async () => {
    acrossChats([
      card("a", "Quote builder", {
        artifacts: [{ name: "q.png", kind: "image", bytes: 4, path: "/q.png", file_id: "pic-1" }],
      }),
    ]);
    const { container } = drawSites(<SitesShelf now={NOW} />, {
      sources: pictureSources(false).sources,
    });
    await waitFor(() => expect(container.querySelector("[data-site-glyph]")).not.toBeNull());
    expect(container.querySelector("[data-site-tile]")).toHaveTextContent("Quote builder");
  });

  it("shows its newest finished job's summary in an inset when it has no picture", async () => {
    acrossChats([card("a", "Renewal tracker")]);
    const { container } = drawSites(<SitesShelf now={NOW} />, {
      summaries: { a: "A table of every renewal due soon." },
    });
    const inset = await waitFor(() => {
      const found = container.querySelector("[data-site-summary]");
      if (!found) throw new Error("no summary yet");
      return found;
    });
    expect(inset).toHaveTextContent("A table of every renewal due soon.");
    expect(inset).toHaveAttribute("data-tile-visual");
  });

  it("wears the browser glyph at 28 px with neither, never a blank cover (M-8)", async () => {
    acrossChats([card("a", "Sign-up page", { state: "starting" })]);
    const { container } = drawSites(<SitesShelf now={NOW} />);
    const glyph = await waitFor(() => {
      const found = container.querySelector("[data-site-glyph]");
      if (!found) throw new Error("no glyph yet");
      return found;
    });
    expect(glyph).toHaveAttribute("data-tile-visual");
    expect(glyph.querySelector('svg[data-icon="browser"]')).toHaveAttribute("width", "28");
    expect(glyph.querySelectorAll("svg")).toHaveLength(1);
  });

  describe("never draws an answer it does not have (C4-1b)", () => {
    const SUMMARY = "A table of every renewal due soon.";
    const held = (summaries: Record<string, string>, refused: string[] = []) => {
      acrossChats([card("a", "Renewal tracker")]);
      const { held: until, release } = gate();
      const drawn = drawSites(<SitesShelf now={NOW} />, {
        summaries,
        work: { held: until, refused },
      });
      const glyphSeen = everDrawn(drawn.container, "[data-site-glyph]");
      return { ...drawn, release, glyphSeen };
    };
    const waiting = async (container: HTMLElement) =>
      waitFor(() => {
        const found = container.querySelector("[data-tile-waiting]");
        if (!found) throw new Error("not waiting yet");
        return found;
      });

    it("while its summary is unread, draws the cover's room with nothing in it, and its name", async () => {
      const { container, reads, glyphSeen } = held({ a: SUMMARY });
      const room = await waiting(container);
      await waitFor(() => expect(reads).toContain("coding_job.work:a"));
      expect(room.children).toHaveLength(0);
      expect(room.textContent).toBe("");
      expect(container.querySelector("[data-site-glyph]")).toBeNull();
      expect(container.querySelector("[data-site-summary]")).toBeNull();
      expect(container.querySelector("[data-site-name]")).toHaveTextContent("Renewal tracker");
      expect(glyphSeen()).toBe(false);
    });

    it("let go with a summary, draws the summary, and the glyph was never drawn", async () => {
      const { container, release, glyphSeen } = held({ a: SUMMARY });
      await waiting(container);
      release();
      await waitFor(() =>
        expect(container.querySelector("[data-site-summary]")).toHaveTextContent(SUMMARY),
      );
      expect(container.querySelector("[data-tile-waiting]")).toBeNull();
      expect(glyphSeen()).toBe(false);
    });

    it("let go empty, draws the glyph", async () => {
      const { container, release } = held({ a: "   " });
      await waiting(container);
      release();
      await waitFor(() => expect(container.querySelector("[data-site-glyph]")).not.toBeNull());
      expect(container.querySelector("[data-tile-waiting]")).toBeNull();
      expect(container.querySelector("[data-site-summary]")).toBeNull();
    });

    it("refused, draws the glyph", async () => {
      const { container, release } = held({ a: SUMMARY }, ["a"]);
      await waiting(container);
      release();
      await waitFor(() => expect(container.querySelector("[data-site-glyph]")).not.toBeNull());
      expect(container.querySelector("[data-tile-waiting]")).toBeNull();
      expect(container.querySelector("[data-site-summary]")).toBeNull();
    });

    it("with no picture and no finished job, draws the glyph on its first paint", async () => {
      acrossChats([card("s", "Sign-up page", { state: "starting" })]);
      const { container } = drawSites(<SitesShelf now={NOW} />);
      const waitingSeen = everDrawn(container, "[data-tile-waiting]");
      const tile = await waitFor(() => {
        const found = container.querySelector("[data-site-tile]");
        if (!found) throw new Error("no tile yet");
        return found;
      });
      expect(tile.querySelector("[data-site-glyph]")).not.toBeNull();
      expect(waitingSeen()).toBe(false);
    });
  });

  describe("asks the shell's main whether it is near view (C4-1a)", () => {
    const options: (IntersectionObserverInit | undefined)[] = [];
    const recording = () => {
      options.length = 0;
      vi.stubGlobal(
        "IntersectionObserver",
        class {
          constructor(_: IntersectionObserverCallback, init?: IntersectionObserverInit) {
            options.push(init);
          }
          observe() {}
          disconnect() {}
        },
      );
    };

    it("names the tile's closest main as its root, one screen of margin", async () => {
      recording();
      acrossChats([card("a", "Renewal tracker")]);
      const { container } = drawSites(
        <main>
          <SitesShelf now={NOW} />
        </main>,
      );
      await waitFor(() => expect(options.length).toBeGreaterThan(0));
      const main = container.querySelector("main");
      expect(main).not.toBeNull();
      for (const init of options) {
        expect(init?.root).toBe(main);
        expect(init?.rootMargin).toBe(`${window.innerHeight}px 0px`);
      }
    });

    it("asks the window, as before, with no main above it", async () => {
      recording();
      acrossChats([card("a", "Renewal tracker")]);
      drawSites(<SitesShelf now={NOW} />);
      await waitFor(() => expect(options.length).toBeGreaterThan(0));
      for (const init of options) {
        expect(init?.root).toBeNull();
        expect(init?.rootMargin).toBe(`${window.innerHeight}px 0px`);
      }
    });
  });

  it("says its foot's three states word for word, with the orb only while Atlas works on it", async () => {
    acrossChats([
      card("w", "Working one", { state: "working", started_at: NOW / 1000 - 60 }),
      card("r", "Ready one", { pull_request: { url: "https://example.invalid/1", state: "open" } }),
      card("f", "Failed one", { state: "failed" }),
      card("d", "Done one"),
    ]);
    const { container } = drawSites(<SitesShelf now={NOW} />);
    await waitFor(() => expect(tiles()).toHaveLength(4));
    const foot = (name: string) =>
      container.querySelector(`[data-site-tile="${name}"] [data-site-foot]`);
    expect(foot("Working one")).toHaveTextContent("Atlas is on it.");
    expect(foot("Working one")?.querySelector("canvas, [data-orb]")).not.toBeNull();
    expect(foot("Ready one")).toHaveTextContent("Ready for your yes");
    expect(foot("Failed one")).toHaveTextContent("Atlas couldn't finish this.");
    expect(foot("Done one")).toBeNull();
    // The one state that waits for him is in the first ink; the others stay in the third (C2 line 2).
    expect(foot("Ready one")?.classList).toContain("text-ink");
    expect(foot("Ready one")?.classList).not.toContain("text-ink-3");
    expect(foot("Working one")?.classList).toContain("text-ink-3");
    expect(foot("Failed one")?.classList).toContain("text-ink-3");
    expect(container.querySelectorAll("canvas, [data-orb]")).toHaveLength(1);
    expect(container.querySelector('[data-icon="pause"]')).toBeNull();
    for (const tile of tiles()) expect(tile.querySelector("button")).toBeNull();
  });

  it("carries its project in data-site, for Escape's return, and opens its view", async () => {
    const user = userEvent.setup();
    const navigator = createNavigator();
    acrossChats([card("a", "Quote builder")]);
    drawSites(<SitesShelf now={NOW} />, { navigator });
    await waitFor(() => expect(tiles()).toHaveLength(1));
    await user.click(tiles()[0] ?? document.body);
    expect(navigator.$nav.get().view).toMatchObject({ site: "Quote builder" });
  });

  it("reads a picture and a summary only once the tile is near view", async () => {
    const observed: Element[] = [];
    vi.stubGlobal(
      "IntersectionObserver",
      class {
        observe(el: Element) {
          observed.push(el);
        }
        disconnect() {}
      },
    );
    acrossChats(FIXTURE.cards);
    const { sources, asked } = pictureSources();
    const { reads } = drawSites(<SitesShelf now={NOW} />, {
      summaries: FIXTURE.summaries,
      sources,
    });
    await waitFor(() => expect(observed.length).toBeGreaterThan(0));
    await new Promise((done) => setTimeout(done, 20));
    expect(reads).toEqual([]);
    expect(asked.filter((a) => a.startsWith("fileBytes"))).toEqual([]);
  });

  it("prints none of the banned words on any of the twelve tiles", async () => {
    const user = userEvent.setup();
    acrossChats(FIXTURE.cards);
    const { container } = drawSites(<SitesShelf now={NOW} />, { summaries: FIXTURE.summaries });
    await waitFor(() => expect(tiles()).toHaveLength(4));
    await user.click(screen.getByRole("button", { name: "All 12" }));
    for (const tile of tiles()) await user.hover(tile);
    const said = [
      container.textContent ?? "",
      ...tiles().map(
        (t) => `${t.getAttribute("aria-label")} ${t.getAttribute("aria-description")}`,
      ),
    ].join(" ");
    expect(said).not.toMatch(BANNED);
    // Every accessible name and description on the shelf (Fable's ruling 4).
    for (const el of container.querySelectorAll("[aria-label], [aria-description]"))
      expect(
        `${el.getAttribute("aria-label") ?? ""} ${el.getAttribute("aria-description") ?? ""}`,
      ).not.toMatch(BANNED);
  });
});

describe("one thing once on Make (Fable's ruling 3)", () => {
  const files = [
    { id: "pic-1", name: "calculator.png", session: "chat-job" },
    { id: "own-1", name: "Banner.png", session: "chat-job" },
  ].map((f, i): ArtifactView => ({
    id: f.id,
    task_id: `task-${f.id}`,
    session_id: f.session,
    reply_id: null,
    name: f.name,
    kind: "image",
    media_type: "image/png",
    size: 4,
    digest: `d-${f.id}`,
    created_at: NOW / 1000 - 60 * (i + 1),
  }));
  const job = card("job", "Pricing calculator", {
    session_id: "chat-job",
    artifacts: [
      {
        name: "calculator.png",
        kind: "image",
        bytes: 4,
        path: "/calculator.png",
        file_id: "pic-1",
      },
    ],
  });
  const gallery = () => (
    <Gallery
      read="ready"
      onRetry={() => {}}
      pieces={piecesFrom(files, [])}
      waiting={[]}
      warning={false}
      now={NOW}
      onOpen={() => {}}
      onEnded={async () => {}}
      onTryAgain={() => {}}
    />
  );
  const pieceIds = () =>
    [...document.querySelectorAll("[data-piece]")].map((p) => p.getAttribute("data-piece"));

  it("draws a job's picture on its site's tile and not among Make's pieces", async () => {
    acrossChats([job]);
    drawSites(gallery());
    await waitFor(() => expect(tiles()).toHaveLength(1));
    expect(pieceIds()).not.toContain("pic-1");
  });

  it("keeps a piece from the same chat that no job saved", async () => {
    acrossChats([job]);
    drawSites(gallery());
    await waitFor(() => expect(tiles()).toHaveLength(1));
    expect(pieceIds()).toContain("own-1");
  });

  it("leaves a piece's picture whole: a user's picture is never cropped (C2 line 1)", async () => {
    acrossChats([job]);
    drawSites(gallery());
    const own = await waitFor(() => {
      const found = document.querySelector('[data-piece="own-1"] [data-piece-picture]');
      if (!found) throw new Error("no piece picture yet");
      return found;
    });
    expect(own.classList).toContain("object-contain");
    expect(own.classList).not.toContain("object-cover");
  });

  it("leaves the picture a piece, as today, while the read is null", () => {
    acrossChats(null);
    drawSites(gallery());
    expect(tiles()).toHaveLength(0);
    expect(pieceIds()).toEqual(expect.arrayContaining(["pic-1", "own-1"]));
  });
});
