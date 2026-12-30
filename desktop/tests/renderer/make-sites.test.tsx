// Make's `Sites and apps`: one tile a project, newest first.
import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { ArtifactView, CodingJobCard } from "../../src/contract/generated";
import { Recent } from "../../src/renderer/app/make/Recent";
import { piecesFrom } from "../../src/renderer/app/make/pieces";
import { SitesShelf } from "../../src/renderer/app/make/sites";
import { projectsOf } from "../../src/renderer/app/make/sites/sites";
import { sitesFixture } from "../../src/renderer/app/make/sites/sites-fixture";
import { createNavigator } from "../../src/renderer/store/nav";
import { acrossChats, drawSites, pictureSources } from "./make-sites-fixtures";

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
  it("reads coding_job.list across chats and draws nothing when the engine has none", async () => {
    acrossChats(null);
    const { container, reads } = drawSites(<SitesShelf now={NOW} />);
    await waitFor(() => expect(reads).toEqual(["coding_job.list:"]));
    expect(container).toBeEmptyDOMElement();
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

  it("stands one piece a project along the lane, the newest first in each row", async () => {
    acrossChats(FIXTURE.cards);
    drawSites(<SitesShelf now={NOW} />, { summaries: FIXTURE.summaries });
    await waitFor(() => expect(tiles()).toHaveLength(12));
    const names = projectsOf(FIXTURE.cards).map((p) => p.name);
    expect(names).toHaveLength(12);
    const rows = [...document.querySelectorAll(".shelf-row")].map((row) =>
      [...row.querySelectorAll("[data-site]")].map((t) => t.getAttribute("data-site")),
    );
    expect(rows).toEqual([
      names.filter((_, i) => i % 2 === 0),
      names.filter((_, i) => i % 2 === 1),
    ]);
    expect(screen.getByRole("heading", { name: "Sites and apps" })).toBeVisible();
  });
});

describe("the fixture (Fable's look, item 2)", () => {});

describe("a site tile", () => {
  it("leads with the newest picture a job saved", async () => {
    acrossChats([
      card("a", "Quote builder", {
        artifacts: [{ name: "q.png", kind: "image", bytes: 4, path: "/q.png", file_id: "pic-1" }],
      }),
    ]);
    const { container } = drawSites(<SitesShelf now={NOW} />);
    await waitFor(() => expect(container.querySelector("[data-site-picture]")).not.toBeNull());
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
    await waitFor(() =>
      expect(container.querySelector("[data-app-cover]")).toHaveTextContent("Quote builder"),
    );
  });

  it("with no picture sets its own name in its window, and where its code is, asking for nothing", async () => {
    acrossChats([card("a", "northwind/site"), card("b", "Sign-up page")]);
    const { container, reads } = drawSites(<SitesShelf now={NOW} />, {
      summaries: { a: "Never read for a cover." },
    });
    await waitFor(() => expect(tiles()).toHaveLength(2));
    const windowOf = (name: string) =>
      container.querySelector(`[data-site-tile="${name}"] [data-shape=window]`);
    expect(windowOf("northwind/site")?.querySelector("[data-app-cover]")).toHaveTextContent(
      "northwind/site",
    );
    expect(windowOf("northwind/site")).toHaveTextContent("github.com/northwind/site");
    expect(windowOf("Sign-up page")).toHaveTextContent(/^Sign-up page/);
    expect(reads.filter((read) => read.startsWith("coding_job.work"))).toEqual([]);
  });

  describe("asks the shell's main whether it is near view", () => {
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

    it("names the closest main as its root, with room to read ahead", async () => {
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
        expect(init?.rootMargin).toBe("600px");
      }
    });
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
    // Under way: Make holds only the apps with something going on, the Library every one.
    state: "working",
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
    <Recent
      read="ready"
      rows={2}
      onRetry={() => {}}
      pieces={piecesFrom(files, [])}
      waiting={[]}
      now={NOW}
      onOpen={() => {}}
      onEnded={async () => {}}
      onTryAgain={() => {}}
      onDismiss={() => undefined}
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

  it("leaves the picture a piece, as today, while the read is null", () => {
    acrossChats(null);
    drawSites(gallery());
    expect(tiles()).toHaveLength(0);
    expect(pieceIds()).toEqual(expect.arrayContaining(["pic-1", "own-1"]));
  });
});
