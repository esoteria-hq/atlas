// The main window's pages are found by the build.
import { cleanup, render, screen } from "@testing-library/react";
import { startTransition, Suspense, useState } from "react";
import { createRoot } from "react-dom/client";
import { describe, expect, it, vi } from "vitest";
import { ApprovalsPage } from "../../src/renderer/app/approvals/ApprovalsPage";
import {
  lazyPage,
  loadPageAhead,
  pageLoading,
  prefetchPages,
} from "../../src/renderer/app/lazy-page";
import { HomeScreen } from "../../src/renderer/app/home/HomeScreen";
import { EVERY_PAGE, TAKEOVERS } from "../../src/renderer/app/shell/nav";
import { pageView, readPageFiles } from "../../src/renderer/app/window-pages";
import { createNavigator, holdNavigator } from "../../src/renderer/store/nav";
import { eventually } from "./eventually";

const Calendar = () => null;
const Meeting = () => null;
const loadMeeting = () => Promise.resolve(Meeting);

describe("the window's own pages", () => {
  it("draw every page the rail and Search go to, and every takeover", () => {
    for (const section of [...EVERY_PAGE.map((page) => page.section), ...TAKEOVERS])
      expect(pageView(section)).toBeTypeOf("function");
  });

  it("keep Home and Needs you in the first chunk, drawn as they are", () => {
    expect(pageView("home")).toBe(HomeScreen);
    expect(pageView("approvals")).toBe(ApprovalsPage);
  });

  // React holds a Suspense fallback 300 ms, so a page clicked before its code loaded drew nothing
  // that long.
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

  it("draw a page gone to while its code was loading, with nothing for React to warn of", async () => {
    // Out of act, which draws a waiting page another way than the window does.
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", false);
    const warned = vi.spyOn(console, "error").mockImplementation(() => undefined);
    let arrive = () => {};
    const code = new Promise<void>((done) => (arrive = done));
    const Rolodex = lazyPage(async () => {
      await code;
      return () => <p>Everyone</p>;
    });
    let go = () => {};
    const Window = () => {
      const [gone, setGone] = useState(false);
      go = () => startTransition(() => setGone(true));
      return <Suspense fallback={<p>Nothing yet</p>}>{gone ? <Rolodex /> : <p>Home</p>}</Suspense>;
    };
    const at = document.createElement("div");
    const root = createRoot(at);
    root.render(<Window />);
    await eventually(() => expect(at.textContent).toBe("Home"));

    go();
    await new Promise((drawn) => setTimeout(drawn, 50));
    arrive();
    await eventually(() => expect(at.textContent).toBe("Everyone"));

    expect(warned.mock.calls.map(([said]) => String(said))).toEqual([]);
    root.unmount();
    warned.mockRestore();
    vi.unstubAllGlobals();
  });

  it("leave the page the user is on in place until the next one can be drawn", async () => {
    sessionStorage.clear();
    const People = lazyPage(async () => () => <p>Everyone</p>);
    const navigator = createNavigator("home");
    const shown = holdNavigator(navigator, (section) =>
      section === "rolodex" ? pageLoading(People) : null,
    );
    shown.go("rolodex");
    expect(navigator.$nav.get().section).toBe("rolodex");
    expect(shown.$nav.get().section).toBe("home");
    // Gone on before it came: the page that was asked for last is the one that shows.
    shown.go("work");
    expect(shown.$nav.get().section).toBe("work");
    await loadPageAhead(People);
    expect(shown.$nav.get().section).toBe("work");
    shown.go("rolodex");
    expect(shown.$nav.get().section).toBe("rolodex");
    sessionStorage.clear();
  });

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
