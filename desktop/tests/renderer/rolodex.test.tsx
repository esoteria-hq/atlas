// The Rolodex list on its pages (rolodex.pages; .scratch/rolodex-wiki/spec.md, The app): every
// page under the tab its top block puts it on, counted; each row a name and a company only, opening
// the page; Add someone asking Atlas; Find asking the engine; Within reach with who could introduce them; how far
// the first fill has read while it goes on; and the list read again on rolodex.changed.
import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { FakeEngine } from "./fake-engine";
import { entryOf, pageOf } from "./fake-rolodex-pages";
import { openMainWindow, railTo } from "./open-main-window";
import { NOW } from "./people-fixtures";

const STOPPED =
  "Atlas stopped filling your Rolodex when it lost access to Google. Reconnect Google to bring in the rest.";
/** The stopped line with its key: the words' own box on the page. */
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
  // Quiet since mid September: going cold.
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
  await railTo(page.user, "Rolodex");
  await screen.findByRole("heading", { level: 1, name: "Rolodex" });
  return page;
}

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(NOW);
});
afterEach(() => vi.useRealTimers());

describe("the Rolodex on its pages", () => {
  it("files every page under the tab its top block gives it, counting each", async () => {
    const engine = engineWith(PRIYA, RAJ, LEO, SAM, NORTHWIND);
    const { user } = await openRolodex(engine);

    expect(await screen.findByRole("tablist", { name: "Who to show" })).toHaveTextContent(
      "Everyone 3Clients 1Prospects 1",
    );
    // Four segments at most (R24): the fourth is the menu key holding the rest.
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
    ).toEqual(["You owe 1", "Going cold 1", "No reply yet 1", "Pitches 1"]);
    await user.keyboard("{Escape}");
    // Whom the user owes first, then who waits on them, then who has gone quiet.
    expect(rowNames()).toEqual(["Priya Shah", "Leo Park", "Raj Mehta"]);

    // Companies are no relationship: they head the pages beside the people's tabs.
    await user.click(
      within(screen.getByRole("tablist", { name: "Companies, deals and topics" })).getByRole(
        "tab",
        { name: "Companies 1" },
      ),
    );
    expect(rowNames()).toEqual(["Northwind"]);
    await pick("You owe 1");
    expect(rowNames()).toEqual(["Priya Shah"]);
    await pick("Going cold 1");
    expect(rowNames()).toEqual(["Raj Mehta"]);
  });

  it("shows each person's name and company only, and opens their page from the row", async () => {
    const engine = engineWith(PRIYA, RAJ);
    const { user } = await openRolodex(engine);

    // What Priya's page says she is, owes and when she was last in touch stays on her page.
    const row = await within(panel()).findByRole("button", { name: /Priya Shah/ });
    expect(row).toHaveTextContent(/^PSPriya ShahNorthwind$/);
    expect(within(panel()).getByRole("button", { name: /Raj Mehta/ })).toHaveTextContent(
      /^RMRaj Mehta$/,
    );
    expect(screen.queryByText(/has been quiet since/)).toBeNull();
    await user.click(row);
    expect(await screen.findByRole("heading", { level: 1, name: "Priya Shah" })).toBeVisible();
    expect(engine.rolodexPages.opened).toEqual(["people/priya-shah.md"]);
  });

  it("lists deals and topics under tabs of their own, each row saying what it is, and opens it", async () => {
    const engine = engineWith(PRIYA, RAJ, NORTHWIND, PILOT, FUNDRAISE);
    const { user } = await openRolodex(engine);

    expect(await screen.findByRole("tablist", { name: "Who to show" })).toHaveTextContent(
      "Everyone 2Clients 1Prospects 1",
    );
    const pagesTabs = screen.getByRole("tablist", { name: "Companies, deals and topics" });
    expect(pagesTabs).toHaveTextContent("Companies 1Deals 1Topics 1");
    // Neither is anyone: Everyone holds the people alone.
    expect(rowNames()).toEqual(["Priya Shah", "Raj Mehta"]);

    await user.click(within(pagesTabs).getByRole("tab", { name: "Deals 1" }));
    const deal = await within(panel()).findByRole("button", { name: /Northwind pilot/ });
    expect(deal).toHaveTextContent(/^NPNorthwind pilotNorthwind · Negotiating · \$48,000$/);
    expect(screen.getByRole("tab", { selected: true })).toHaveTextContent("Deals 1");

    await user.click(within(pagesTabs).getByRole("tab", { name: "Topics 1" }));
    expect(
      await within(panel()).findByRole("button", { name: /Series A fundraise/ }),
    ).toHaveTextContent(/^SASeries A fundraisePriya Shah and Raj Mehta$/);

    await user.click(within(pagesTabs).getByRole("tab", { name: "Deals 1" }));
    await user.click(await within(panel()).findByRole("button", { name: /Northwind pilot/ }));
    expect(await screen.findByRole("heading", { level: 1, name: "Northwind pilot" })).toBeVisible();
    expect(engine.rolodexPages.opened).toEqual(["deals/northwind-pilot.md"]);
  });

  it("R106: sits in the reading column, as the pages beside it in the rail do", async () => {
    await openRolodex(engineWith(PRIYA, RAJ));
    expect(document.querySelector("main [data-page-column]")).toHaveAttribute(
      "data-page-column",
      "read",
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

  it("Add someone asks Atlas in a chat", async () => {
    const engine = engineWith(PRIYA);
    const { user } = await openRolodex(engine);

    await user.click(await screen.findByRole("button", { name: "Add someone" }));
    expect((await engine.nextRun()).prompt).toBe("Add someone to my Rolodex");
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
    // However each press reached the engine, it opened one chat and took one message.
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
    // The engine makes the chat, then restarts before its answer reaches the window.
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
    // Connected again, the window asks whether the lost ask landed before it is pressed again.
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
        "Atlas is still filling your Rolodex: it has read back to Aug 1 so far.",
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
    await waitFor(() => expect(screen.queryByText(/still filling your Rolodex/)).toBeNull());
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
      await screen.findByText("Atlas is still filling your Rolodex: 34 people left to read."),
    ).toBeVisible();

    engine.rolodexPages.firstFill = { ...engine.rolodexPages.firstFill, people_left: 8 };
    act(() => engine.rolodexChanged());
    expect(
      await screen.findByText("Atlas is still filling your Rolodex: 8 people left to read."),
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
    // One line, the engine's own words of how far it is (R29).
    expect(
      await screen.findByRole("heading", { name: /^Atlas is still filling your Rolodex/ }),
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
        name: "Atlas is still filling your Rolodex: 2 people left to read.",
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
    expect(screen.queryByText(/still filling your Rolodex/)).toBeNull();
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
      "Atlas stopped filling your Rolodex when it lost access to Google (dana@northwind.io). Reconnect Google to bring in the rest.",
    );
    expect(line).toBeVisible();
    expect(
      screen.getByText("Atlas is still filling your Rolodex: it has read back to Aug 1 so far."),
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
