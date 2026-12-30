// The Rolodex list on its pages.
import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { forgetAsked } from "../../src/renderer/store/asked";
import { FakeEngine } from "./fake-engine";
import { FakeMeetings } from "./fake-meetings";
import { entryOf, pageOf } from "./fake-rolodex-pages";
import { openMainWindow, railTo } from "./open-main-window";
import { NOW } from "./people-fixtures";

const STOPPED =
  "Atlas stopped building your People list when it lost access to Google. Reconnect Google to bring in the rest.";
async function stoppedLine(): Promise<HTMLElement> {
  const box = (await screen.findByText(STOPPED)).parentElement;
  if (!box) throw new Error("the stopped line has no box");
  return box;
}
const panel = () => screen.getByRole("tabpanel");
const rowNames = () =>
  within(panel())
    .getAllByRole("button")
    .map((row) => row.querySelector("b")?.textContent);

const PRIYA = entryOf({
  path: "people/priya-shah.md",
  name: "Priya Shah",
  title: "VP Sales",
  company: "companies/northwind.md",
  company_name: "Northwind",
  relationship: "client",
  tab: "clients",
  last_touch: "2026-10-08",
  user_owes: 1,
  labels: ["VIP"],
});
const RAJ = entryOf({
  path: "people/raj-mehta.md",
  name: "Raj Mehta",
  relationship: "prospect",
  tab: "prospects",
  last_touch: "2026-09-15",
});
const LEO = entryOf({
  path: "people/leo-park.md",
  name: "Leo Park",
  tab: "no_reply_yet",
  waiting_on_user: true,
  last_touch: "2026-10-07",
});
const SAM = entryOf({
  path: "people/sam-pitch.md",
  name: "Sam Pitch",
  pitch: true,
  tab: "pitches",
});
const NORTHWIND = entryOf({
  path: "companies/northwind.md",
  name: "Northwind",
  relationship: "client",
});
const NINA = entryOf({ path: "people/nina-ross.md", name: "Nina Ross" });
const PILOT = entryOf({
  path: "deals/northwind-pilot.md",
  name: "Northwind pilot",
  company: "companies/northwind.md",
  company_name: "Northwind",
  deal: {
    name: "Northwind pilot",
    stage: "negotiating",
    crm_stage: "Contract sent",
    amount: 48000,
    currency: "USD",
    close: "2026-10-30",
    people: [{ path: PRIYA.path, name: "Priya Shah" }],
    page: "deals/northwind-pilot.md",
  },
  open_deal: {
    name: "Northwind pilot",
    amount: 48000,
    currency: "USD",
    stage: "negotiating",
    close: "2026-10-30",
    last_touch: null,
  },
  people: [{ path: PRIYA.path, name: "Priya Shah" }],
});
const FUNDRAISE = entryOf({
  path: "topics/series-a-fundraise.md",
  name: "Series A fundraise",
  people: [
    { path: PRIYA.path, name: "Priya Shah" },
    { path: RAJ.path, name: "Raj Mehta" },
  ],
});

function engineWith(...entries: ReturnType<typeof entryOf>[]): FakeEngine {
  const engine = new FakeEngine();
  for (const entry of entries) engine.rolodexPages.add(pageOf(entry));
  return engine;
}

async function openRolodex(engine: FakeEngine) {
  const page = await openMainWindow({ engine });
  await railTo(page.user, "People");
  await screen.findByRole("heading", { level: 1, name: "People" });
  return page;
}

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(NOW);
});
afterEach(() => {
  forgetAsked();
  vi.useRealTimers();
});

describe("the Rolodex on its pages", () => {
  it("files every page under the tab its top block gives it, promoting You owe and Going cold", async () => {
    const engine = engineWith(PRIYA, RAJ, LEO, SAM, NORTHWIND);
    const { user } = await openRolodex(engine);

    const tabs = await screen.findByRole("tablist", { name: "Who to show" });
    expect(tabs).toHaveTextContent("Everyone 3You owe 1, needs your follow-upGoing cold 1");
    const pick = async (name: string) => {
      await user.click(screen.getByRole("button", { name: /^More relationships/ }));
      await user.click(
        within(await screen.findByRole("menu")).getByRole("menuitemradio", { name }),
      );
    };
    await user.click(screen.getByRole("button", { name: "More relationships" }));
    expect(
      within(await screen.findByRole("menu"))
        .getAllByRole("menuitemradio")
        .map((item) => item.textContent),
    ).toEqual(["Clients 1", "Prospects 1", "No reply yet 1", "Pitches 1"]);
    await user.keyboard("{Escape}");
    expect(rowNames()).toEqual(["Priya Shah", "Leo Park", "Raj Mehta"]);

    await user.click(
      within(screen.getByRole("tablist", { name: "Companies, deals and topics" })).getByRole(
        "tab",
        { name: "Companies 1" },
      ),
    );
    expect(rowNames()).toEqual(["Northwind"]);
    expect(within(panel()).getByRole("button", { name: /Northwind/ })).toHaveTextContent(
      /^NNorthwindClient$/,
    );

    await user.click(within(tabs).getByRole("tab", { name: /You owe/ }));
    expect(rowNames()).toEqual(["Priya Shah"]);
    await user.click(within(tabs).getByRole("tab", { name: /Going cold/ }));
    expect(rowNames()).toEqual(["Raj Mehta"]);
    await pick("Clients 1");
    expect(rowNames()).toEqual(["Priya Shah"]);
  });

  it("shows rich scannable rows with the deal's figure in ink, You owe, Waiting on you, and Quiet days", async () => {
    const priyaWithDeal = entryOf({
      ...PRIYA,
      waiting_on_user: true,
      open_deal: {
        name: "Northwind pilot",
        amount: 48000,
        currency: "USD",
        stage: "negotiating",
        close: "2026-10-30",
        last_touch: null,
      },
    });
    const engine = engineWith(priyaWithDeal, RAJ, LEO);
    const { user } = await openRolodex(engine);

    const priyaRow = await within(panel()).findByRole("button", { name: /Priya Shah/ });
    expect(priyaRow).toHaveTextContent(
      /^PSPriya ShahClient · VP Sales, NorthwindNorthwind pilot\$48,000 to earnYou owe 1 thing$/,
    );
    expect(priyaRow).not.toHaveTextContent("Waiting for your reply");
    const deal = within(priyaRow).getByText("$48,000");
    expect(deal).toHaveClass("text-ink");
    expect(deal.parentElement?.querySelector(".bg-grow")).not.toBeNull();

    const leoRow = within(panel()).getByRole("button", { name: /Leo Park/ });
    expect(leoRow).toHaveTextContent(/^LPLeo ParkWaiting for your reply$/);

    const rajRow = within(panel()).getByRole("button", { name: /Raj Mehta/ });
    expect(rajRow).toHaveTextContent(/^RMRaj MehtaProspectQuiet since Sep 15$/);
    expect(screen.queryByText(/has been quiet since/)).toBeNull();

    await user.click(priyaRow);
    expect(await screen.findByRole("heading", { level: 1, name: "Priya Shah" })).toBeVisible();
    expect(engine.rolodexPages.opened).toEqual(["people/priya-shah.md"]);
  });

  it("with few enough to know by sight, each card says what is next with them", async () => {
    const meetings = new FakeMeetings([
      {
        id: "sync",
        title: "Northwind sync",
        start: new Date(2026, 9, 11, 16).toISOString(),
        end: new Date(2026, 9, 11, 17).toISOString(),
        attendees: ["Priya Shah"],
        brief: { state: "absent" },
      },
    ]);
    const { user } = await openMainWindow({
      engine: engineWith(PRIYA, RAJ),
      sources: meetings.sources,
    });
    await railTo(user, "People");

    const priya = await within(panel()).findByRole("button", { name: /Priya Shah/ });
    expect(await within(priya).findByText("Northwind sync")).toBeVisible();
    expect(priya).toHaveTextContent("Northwind syncSun 4 pm");
    expect(within(panel()).getByRole("button", { name: /Raj Mehta/ })).not.toHaveTextContent(
      "Northwind sync",
    );
  });

  it("lists deals and topics under tabs of their own, each row saying what it is, and opens it", async () => {
    const engine = engineWith(PRIYA, RAJ, NORTHWIND, PILOT, FUNDRAISE);
    const { user } = await openRolodex(engine);

    expect(await screen.findByRole("tablist", { name: "Who to show" })).toHaveTextContent(
      "Everyone 2You owe 1, needs your follow-upGoing cold 1",
    );
    const pagesTabs = screen.getByRole("tablist", { name: "Companies, deals and topics" });
    expect(pagesTabs).toHaveTextContent("Companies 1Deals 1Topics 1");
    expect(rowNames()).toEqual(["Priya Shah", "Raj Mehta"]);

    await user.click(within(pagesTabs).getByRole("tab", { name: "Deals 1" }));
    const deal = await within(panel()).findByRole("button", { name: /Northwind pilot/ });
    expect(deal).toHaveTextContent(/^Northwind pilotNegotiating · NorthwindPS\$48,000 to earn$/);
    expect(screen.getByRole("tab", { selected: true })).toHaveTextContent("Deals 1");

    await user.click(within(pagesTabs).getByRole("tab", { name: "Topics 1" }));
    expect(
      await within(panel()).findByRole("button", { name: /Series A fundraise/ }),
    ).toHaveTextContent(/^Series A fundraisePriya Shah and Raj MehtaPSRM$/);

    await user.click(within(pagesTabs).getByRole("tab", { name: "Deals 1" }));
    await user.click(await within(panel()).findByRole("button", { name: /Northwind pilot/ }));
    expect(await screen.findByRole("heading", { level: 1, name: "Northwind pilot" })).toBeVisible();
    expect(engine.rolodexPages.opened).toEqual(["deals/northwind-pilot.md"]);
  });

  it("keeps the window's height, its people going sideways in stretches by who waits and how lately", async () => {
    const { user } = await openRolodex(engineWith(PRIYA, RAJ));
    expect(document.querySelector("main [data-page-column]")).toHaveAttribute(
      "data-page-column",
      "walk",
    );

    await user.click(await within(panel()).findByRole("button", { name: /Priya Shah/ }));
    await screen.findByRole("heading", { level: 1, name: "Priya Shah" });
    expect(document.querySelector("main [data-page-column]")).toHaveAttribute(
      "data-page-column",
      "walk",
    );
  });

  it("the pointer passing over rows reads no page, so Atlas writes no overview for it", async () => {
    const engine = engineWith(PRIYA, RAJ, LEO);
    await openRolodex(engine);
    await screen.findByRole("tablist", { name: "Who to show" });

    for (const row of within(panel()).getAllByRole("button")) fireEvent.pointerEnter(row);
    await act(async () => {
      await new Promise((settle) => setTimeout(settle, 50));
    });

    expect(engine.rolodexPages.opened).toEqual([]);
  });

  it("a card reached by key or hand offers the one thing to do about them, and no other does", async () => {
    const engine = engineWith(PRIYA, RAJ, LEO);
    const { user } = await openRolodex(engine);
    const leo = await within(panel()).findByRole("button", { name: /Leo Park/ });
    expect(screen.queryByRole("button", { name: /^Draft a reply/ })).toBeNull();

    act(() => leo.focus());
    await user.click(await screen.findByRole("button", { name: "Draft a reply: Leo Park" }));

    expect((await engine.nextRun()).prompt).toBe(
      `Draft a reply (Leo Park, People page ${LEO.path})`,
    );
    // The key pressed is seen to have been: the card says it is being drafted.
    expect(await within(panel()).findByRole("status")).toHaveTextContent("Drafting");
    expect(leo).not.toHaveTextContent("Waiting for your reply");
    act(() =>
      within(panel())
        .getByRole("button", { name: /Raj Mehta/ })
        .focus(),
    );
    expect(await screen.findByRole("button", { name: "Check in: Raj Mehta" })).toBeVisible();
    expect(screen.queryByRole("button", { name: /^Draft a reply/ })).toBeNull();
    expect(engine.rolodexPages.opened).toEqual([]);
  });

  it("Add someone opens the manual add drawer and offers Ask Atlas instead", async () => {
    const engine = engineWith(PRIYA);
    const { user } = await openRolodex(engine);

    await user.click(await screen.findByRole("button", { name: "Add someone" }));
    const drawer = await screen.findByRole("dialog", { name: "Add to People" });
    await user.click(within(drawer).getByRole("button", { name: "Ask Atlas instead" }));
    expect((await engine.nextRun()).prompt).toBe("Add someone to People");
  });

  it("finds pages through the engine once typing settles", async () => {
    const engine = engineWith(PRIYA, RAJ, LEO);
    const { user } = await openRolodex(engine);
    await screen.findByRole("tablist", { name: "Who to show" });

    await user.type(screen.getByRole("textbox", { name: "Find someone" }), "VIP");
    await waitFor(() =>
      expect(
        engine.requests
          .filter((r) => r.method === "rolodex.pages")
          .map((r) => (r.params as { words?: string }).words),
      ).toContain("VIP"),
    );
    await waitFor(() => expect(rowNames()).toEqual(["Priya Shah"]));
  });

  it("finding a name only a company and a pitch hold shows the company, and Enter opens it", async () => {
    const pitch = entryOf({ ...SAM, company: "companies/northwind.md", company_name: "Northwind" });
    const engine = engineWith(RAJ, NORTHWIND, pitch);
    const { user } = await openRolodex(engine);
    await screen.findByRole("tablist", { name: "Who to show" });

    const find = screen.getByRole("textbox", { name: "Find someone" });
    await user.type(find, "Northwind");
    await waitFor(() =>
      expect(screen.getByRole("tab", { selected: true })).toHaveTextContent(/Companies/),
    );
    expect(rowNames()).toEqual(["Northwind"]);
    expect(panel()).not.toHaveTextContent("No one called");

    await user.type(find, "{Enter}");
    await screen.findByRole("heading", { level: 1, name: "Northwind" });
    expect(engine.requests.map((r) => r.method)).not.toContain("prompt.submit");
  });

  it("shows who is within reach and through whom, each opening their page", async () => {
    const engine = engineWith(PRIYA, NINA);
    engine.rolodexPages.withinReach = [
      {
        page: { path: NINA.path, name: "Nina Ross" },
        via: [{ path: PRIYA.path, name: "Priya Shah" }],
      },
    ];
    const { user } = await openRolodex(engine);

    const reach = await screen.findByRole("region", { name: "Within reach" });
    expect(screen.queryByRole("button", { name: /Within reach/ })).toBeNull();
    expect(reach).toHaveTextContent("Nina Ross");
    expect(reach).toHaveTextContent(/through\s*Priya Shah/);
    expect(
      within(reach).getByRole("button", {
        name: "Ask for the intro to Nina Ross, through Priya Shah",
      }),
    ).toBeEnabled();
    await user.click(within(reach).getByRole("button", { name: "Priya Shah" }));
    expect(await screen.findByRole("heading", { level: 1, name: "Priya Shah" })).toBeVisible();
  });

  it("asks for the intro once when the button is pressed twice", async () => {
    const engine = engineWith(PRIYA, NINA);
    engine.rolodexPages.withinReach = [
      {
        page: { path: NINA.path, name: "Nina Ross" },
        via: [{ path: PRIYA.path, name: "Priya Shah" }],
      },
    ];
    const { user } = await openRolodex(engine);
    const ask = await screen.findByRole("button", {
      name: "Ask for the intro to Nina Ross, through Priya Shah",
    });

    await user.click(ask);
    await user.click(ask);

    await waitFor(() => expect(engine.requests.map((r) => r.method)).toContain("prompt.submit"));
    await new Promise((resolve) => setTimeout(resolve, 50));
    const chats = new Set(
      engine.requests.flatMap((r) =>
        r.method === "prompt.submit" ? [(r.params as { session_id: string }).session_id] : [],
      ),
    );
    const messages = new Set(
      engine.requests.flatMap((r) =>
        r.method === "prompt.submit"
          ? [(r.params as { client_message_id?: string }).client_message_id]
          : [],
      ),
    );
    expect([chats.size, messages.size]).toEqual([1, 1]);
  });

  it("asks for the intro once when its chat was made but a restart lost the answer", async () => {
    const engine = engineWith(PRIYA, NINA);
    engine.rolodexPages.withinReach = [
      {
        page: { path: NINA.path, name: "Nina Ross" },
        via: [{ path: PRIYA.path, name: "Priya Shah" }],
      },
    ];
    const { user } = await openRolodex(engine);
    const create = engine.handlers["session.create"];
    engine.handlers["session.create"] = (params, exchange) => {
      engine.handlers["session.create"] = create;
      create(params, {
        ...exchange,
        answer: (result) => {
          exchange.answer(result);
          engine.restart();
        },
      });
    };
    const name = "Ask for the intro to Nina Ross, through Priya Shah";

    await user.click(await screen.findByRole("button", { name }));
    const [made] = engine.requestKeys.sent.filter(({ method }) => method === "session.create");
    await waitFor(() =>
      expect(
        engine.requests.some(
          ({ method, params }) =>
            method === "request.status" &&
            (params as { request_key: string }).request_key === made?.key,
        ),
      ).toBe(true),
    );
    await user.click(await screen.findByRole("button", { name }));

    await waitFor(() => expect(engine.calls).toContain("prompt.submit"));
    await new Promise((resolve) => setTimeout(resolve, 50));
    expect(engine.calls.filter((method) => method === "prompt.submit")).toHaveLength(1);
  });

  it("says how far back the first fill has read while it goes on, and nothing once done", async () => {
    const engine = engineWith(PRIYA);
    engine.rolodexPages.firstFill = {
      begun: true,
      done: false,
      going_on: true,
      reached_back_to: "2026-08-01",
      people_left: null,
      stopped_by: null,
    };
    await openRolodex(engine);
    expect(
      await screen.findByText(
        "Atlas is still building your People list: it has read back to Aug 1 so far.",
      ),
    ).toBeVisible();

    engine.rolodexPages.firstFill = {
      begun: true,
      done: true,
      going_on: false,
      reached_back_to: "2026-07-01",
      people_left: null,
      stopped_by: null,
    };
    act(() => engine.rolodexChanged());
    await waitFor(() => expect(screen.queryByText(/still building your People list/)).toBeNull());
  });

  it("once the mail is read back, says how many people are left to read as they go", async () => {
    const engine = engineWith(PRIYA);
    engine.rolodexPages.firstFill = {
      begun: true,
      done: false,
      going_on: true,
      reached_back_to: null,
      people_left: 34,
      stopped_by: null,
    };
    await openRolodex(engine);
    expect(
      await screen.findByText("Atlas is still building your People list: 34 people left to read."),
    ).toBeVisible();

    engine.rolodexPages.firstFill = { ...engine.rolodexPages.firstFill, people_left: 8 };
    act(() => engine.rolodexChanged());
    expect(
      await screen.findByText("Atlas is still building your People list: 8 people left to read."),
    ).toBeVisible();
  });

  it("an empty Rolodex still filling says so", async () => {
    const engine = new FakeEngine();
    engine.rolodexPages.firstFill = {
      begun: true,
      done: false,
      going_on: true,
      reached_back_to: null,
      people_left: null,
      stopped_by: null,
    };
    await openRolodex(engine);
    expect(
      await screen.findByRole("heading", { name: /^Atlas is still building your People list/ }),
    ).toBeVisible();
  });

  it("an empty Rolodex a lost sign-in stopped says so, with Reconnect, then fills again", async () => {
    const engine = new FakeEngine();
    const google = engine.connect("dana@northwind.io");
    engine.signedOut("dana@northwind.io", "Google no longer accepts Atlas's sign-in.");
    engine.rolodexPages.firstFill = {
      begun: true,
      done: false,
      going_on: false,
      reached_back_to: null,
      people_left: null,
      stopped_by: { connection_id: google.id, app: "Google", account: null },
    };
    await openRolodex(engine);
    expect(await screen.findByRole("heading", { name: STOPPED })).toBeVisible();
    expect(screen.queryByText("Atlas adds people as you work with them.")).toBeNull();

    engine.rolodexPages.firstFill = {
      ...engine.rolodexPages.firstFill,
      going_on: true,
      people_left: 2,
      stopped_by: null,
    };
    act(() => engine.rolodexChanged());
    expect(
      await screen.findByRole("heading", {
        name: "Atlas is still building your People list: 2 people left to read.",
      }),
    ).toBeVisible();
    expect(screen.queryByText(STOPPED)).toBeNull();
  });

  it("Reconnect on the stopped line opens Google's own drawer", async () => {
    const engine = new FakeEngine();
    const google = engine.connect("dana@northwind.io");
    engine.signedOut("dana@northwind.io", "Google no longer accepts Atlas's sign-in.");
    engine.rolodexPages.firstFill = {
      begun: true,
      done: false,
      going_on: false,
      reached_back_to: null,
      people_left: null,
      stopped_by: { connection_id: google.id, app: "Google", account: null },
    };
    const page = await openRolodex(engine);
    await page.user.click(
      within(await stoppedLine()).getByRole("button", { name: "Reconnect Google" }),
    );
    expect(await screen.findByRole("dialog", { name: "Reconnect Google" })).toBeVisible();
  });

  it("pages already added stay listed, the stopped line under them", async () => {
    const engine = engineWith(PRIYA);
    const google = engine.connect("dana@northwind.io");
    engine.signedOut("dana@northwind.io", "Google no longer accepts Atlas's sign-in.");
    engine.rolodexPages.firstFill = {
      begun: true,
      done: false,
      going_on: false,
      reached_back_to: "2026-08-01",
      people_left: null,
      stopped_by: { connection_id: google.id, app: "Google", account: null },
    };
    await openRolodex(engine);
    const line = await stoppedLine();
    expect(rowNames()).toEqual(["Priya Shah"]);
    expect(screen.queryByText(/still building your People list/)).toBeNull();
    expect(within(line).getByRole("button", { name: "Reconnect Google" })).toBeVisible();
  });

  it("with another mailbox still reading, says both and names the lost one", async () => {
    const engine = new FakeEngine();
    const lost = engine.connect("dana@northwind.io");
    engine.connect("dana@example.com");
    engine.signedOut("dana@northwind.io", "Google no longer accepts Atlas's sign-in.");
    engine.rolodexPages.firstFill = {
      begun: true,
      done: false,
      going_on: true,
      reached_back_to: "2026-08-01",
      people_left: null,
      stopped_by: { connection_id: lost.id, app: "Google", account: "dana@northwind.io" },
    };
    await openRolodex(engine);
    const line = await screen.findByText(
      "Atlas stopped building your People list when it lost access to Google (dana@northwind.io). Reconnect Google to bring in the rest.",
    );
    expect(line).toBeVisible();
    expect(
      screen.getByText(
        "Atlas is still building your People list: it has read back to Aug 1 so far.",
      ),
    ).toBeVisible();
    expect(screen.queryByText("Atlas adds people as you work with them.")).toBeNull();
  });

  it("reads the list again when the engine says the Rolodex changed", async () => {
    const engine = engineWith(PRIYA);
    await openRolodex(engine);
    await screen.findByRole("tablist", { name: "Who to show" });
    expect(rowNames()).toEqual(["Priya Shah"]);

    engine.rolodexPages.add(pageOf(RAJ));
    act(() => engine.rolodexChanged());
    await waitFor(() => expect(rowNames()).toEqual(["Priya Shah", "Raj Mehta"]));
  });
});
