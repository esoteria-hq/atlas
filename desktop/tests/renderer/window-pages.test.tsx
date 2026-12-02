// The main window's pages are found by the build: each folder's `page.ts` names the pages it draws,
// and the window checks them as it loads, every mistake failing with words that name the fix. (An
// id a file gives its pages but not `Places`, the other way round, or a place that isn't a page
// fails tsc instead; a place given another id's page fails tests/skills/test_ui_map.py.)
import { cleanup, render, screen } from "@testing-library/react";
import { Suspense } from "react";
import { describe, expect, it, vi } from "vitest";
import { ApprovalsPage } from "../../src/renderer/app/approvals/ApprovalsPage";
import { lazyPage, loadPageAhead, prefetchPages } from "../../src/renderer/app/lazy-page";
import { HomeScreen } from "../../src/renderer/app/home/HomeScreen";
import { EVERY_PAGE, TAKEOVERS } from "../../src/renderer/app/shell/nav";
import { pageView, readPageFiles } from "../../src/renderer/app/window-pages";

const Calendar = () => null;
const Meeting = () => null;
const loadMeeting = () => Promise.resolve(Meeting);

describe("the window's own pages", () => {
  it("draw every page the rail and Search go to, and every takeover", () => {
    for (const section of [...EVERY_PAGE.map((page) => page.section), ...TAKEOVERS])
      expect(pageView(section)).toBeTypeOf("function");
  });

  // The component itself, not a lazy wrapper: these draw with the window's first frame.
  it("keep Home and Needs you in the first chunk, drawn as they are", () => {
    expect(pageView("home")).toBe(HomeScreen);
    expect(pageView("approvals")).toBe(ApprovalsPage);
  });

  // ESO-484: a page clicked before the idle loads reached it drew nothing for 300 ms (React holds
  // a Suspense fallback that long), measured on the Rolodex and Routines just after launch.
  it("draw a lazy page at once once its code was asked for ahead", async () => {
    const Rolodex = lazyPage(async () => () => <p>Everyone</p>);
    await loadPageAhead(Rolodex);

    render(
      <Suspense fallback={<p>Nothing yet</p>}>
        <Rolodex />
      </Suspense>,
    );

    expect(screen.getByText("Everyone")).toBeInTheDocument();
    expect(screen.queryByText("Nothing yet")).toBeNull();
    cleanup();
  });

  // ESO-484: Routines clicked 22 ms after the window drew stayed blank 300 ms (run
  // 2026-11-25-14-22-47-35): its code waited for the window to be idle.
  it("load the pages given first right after the window's first frame, idle or not", async () => {
    vi.stubGlobal("requestIdleCallback", () => 0);
    vi.stubGlobal("cancelIdleCallback", () => undefined);
    let loads = 0;
    const Routines = lazyPage(async () => {
      loads += 1;
      return () => <p>Routines</p>;
    });

    const stop = prefetchPages([], [Routines]);
    await new Promise((frame) => requestAnimationFrame(frame));
    stop();
    vi.unstubAllGlobals();

    expect(loads).toBe(1);
  });

  it("ask for the code of the page a section opens, and nothing for a first-chunk one", async () => {
    await expect(loadPageAhead(pageView("rolodex"))).resolves.toBeUndefined();
    await expect(loadPageAhead(pageView("home"))).resolves.toBeUndefined();
  });

  // One component, so React keeps the page mounted going from a person to their company.
  it("draw a person and a company with one view, so going between them keeps it", () => {
    expect(pageView("company")).toBe(pageView("person"));
  });
});

describe("a folder's page.ts", () => {
  it("gives each page its view and how it loads", () => {
    const pages = readPageFiles({
      "./calendar/page.ts": { pages: { calendar: { loads: "first-chunk", view: Calendar } } },
      "./meeting/page.ts": { pages: { meeting: { loads: "lazy", view: loadMeeting } } },
    });

    expect(pages.get("calendar")).toEqual({ loads: "first-chunk", view: Calendar });
    expect(pages.get("meeting")).toEqual({ loads: "lazy", view: loadMeeting });
  });

  it("fails when two folders draw one page", () => {
    expect(() =>
      readPageFiles({
        "./calendar/page.ts": { pages: { calendar: { loads: "first-chunk", view: Calendar } } },
        "./meeting/page.ts": {
          pages: {
            calendar: { loads: "first-chunk", view: Calendar },
            meeting: { loads: "lazy", view: loadMeeting },
          },
        },
      }),
    ).toThrow(
      'app/calendar/page.ts and app/meeting/page.ts both draw "calendar": keep it in one of them.',
    );
  });

  it("fails when it exports no pages", () => {
    expect(() =>
      readPageFiles({
        "./calendar/page.ts": { calendar: { loads: "first-chunk", view: Calendar } },
        "./meeting/page.ts": { pages: { meeting: { loads: "lazy", view: loadMeeting } } },
      }),
    ).toThrow(
      "app/calendar/page.ts exports no `pages`: export `pages`, each page's id to its view and how it loads (app/window-pages.ts, PageFile).",
    );
  });

  it("fails when a page has no view", () => {
    expect(() =>
      readPageFiles({
        "./calendar/page.ts": { pages: { calendar: { loads: "first-chunk", view: Calendar } } },
        "./meeting/page.ts": { pages: { meeting: { loads: "lazy" } } },
      }),
    ).toThrow(
      'app/meeting/page.ts gives "meeting" no view: give it `{ loads: "first-chunk", view: Component }` or `{ loads: "lazy", view: () => import(…) }`.',
    );
  });
});
