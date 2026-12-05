// Focus the user moved while a page arrived stays where they put it.
import { useStore } from "@nanostores/react";
import { QueryClient } from "@tanstack/react-query";
import { act, render, screen, waitFor, within } from "@testing-library/react";
import { atom, type WritableAtom } from "nanostores";
import { useRef } from "react";
import { expect, it, vi } from "vitest";
import type { CampaignView } from "../../src/contract/generated";
import { useKeepPlace } from "../../src/renderer/app/shell/keep-place";
import { back, navigate, navInit, type NavState } from "../../src/renderer/app/shell/nav-stack";
import type { MenuCommand } from "../../src/renderer/app/shell/use-menu-commands";
import { AREAS } from "../../src/renderer/app/work/areas";
import { FakeEngine } from "./fake-engine";
import { engineSkill } from "./fake-skills";
import { openMainWindow, railTo } from "./open-main-window";
import { sessionLog } from "./open-session";

function Window({
  $nav,
  $drawn,
  $overlay,
}: {
  $nav: WritableAtom<NavState>;
  $drawn: WritableAtom<boolean>;
  $overlay: WritableAtom<"menu" | "dialog" | null>;
}) {
  const main = useRef<HTMLElement>(null);
  useKeepPlace(main, $nav);
  const { section } = useStore($nav);
  const drawn = useStore($drawn);
  const overlay = useStore($overlay);
  return (
    <>
      <nav aria-label="Atlas">
        <button type="button">Acme</button>
        <button type="button">Calendar</button>
      </nav>
      <main ref={main} tabIndex={-1}>
        {section === "home" && drawn && (
          <div data-list-key="starter:qbr">
            <button type="button" data-roving="">
              Draft the QBR
            </button>
          </div>
        )}
      </main>
      {overlay === "menu" && (
        <div role="menu" aria-label="Account">
          <button type="button" role="menuitem">
            Sign out
          </button>
        </div>
      )}
      {overlay === "dialog" && (
        <div role="dialog" aria-label="Search">
          <button type="button">Close</button>
        </div>
      )}
    </>
  );
}

function open() {
  const $nav = atom<NavState>(navInit("home"));
  const $drawn = atom(true);
  const $overlay = atom<"menu" | "dialog" | null>(null);
  render(<Window $nav={$nav} $drawn={$drawn} $overlay={$overlay} />);
  return { $nav, $drawn, $overlay };
}

const frame = () => act(() => new Promise<void>((done) => requestAnimationFrame(() => done())));

const key = (name: string) => screen.getByRole("button", { name });

async function backBeforeTheRowDraws() {
  const opened = open();
  act(() => key("Draft the QBR").focus());
  act(() => key("Calendar").focus());
  act(() => opened.$nav.set(navigate(opened.$nav.get(), "calendar")));
  await frame();
  act(() => opened.$drawn.set(false));
  act(() => opened.$nav.set(back(opened.$nav.get(), "home")));
  await frame();
  expect(document.activeElement?.tagName).toBe("MAIN");
  return opened;
}

it("an arrival leaves focus on the rail key it was moved to before the frame", async () => {
  const { $nav } = open();
  act(() => key("Calendar").focus());
  act(() => $nav.set(navigate($nav.get(), "calendar")));
  act(() => key("Acme").focus());
  await frame();
  expect(document.activeElement).toBe(key("Acme"));
});

it("a row drawn late on coming back leaves focus on the rail key it was moved to", async () => {
  const { $drawn } = await backBeforeTheRowDraws();
  act(() => key("Acme").focus());
  act(() => $drawn.set(true));
  await frame();
  expect(screen.getByRole("button", { name: "Draft the QBR" })).toBeInTheDocument();
  expect(document.activeElement).toBe(key("Acme"));
});

it.each(["menu", "dialog"] as const)(
  "a row drawn late on coming back leaves focus in an open %s outside the page",
  async (overlay) => {
    const { $drawn, $overlay } = await backBeforeTheRowDraws();
    act(() => $overlay.set(overlay));
    const inside = screen.getByRole(overlay === "menu" ? "menuitem" : "button", {
      name: overlay === "menu" ? "Sign out" : "Close",
    });
    act(() => inside.focus());
    act(() => $drawn.set(true));
    await frame();
    expect(screen.getByRole("button", { name: "Draft the QBR" })).toBeInTheDocument();
    expect(document.activeElement).toBe(inside);
  },
);

function fakeMenu() {
  let listener: (cmd: MenuCommand) => void = () => undefined;
  return {
    send: (cmd: MenuCommand) => act(() => listener(cmd)),
    menu: {
      onCommand: (l: (cmd: MenuCommand) => void) => {
        listener = l;
        return () => {
          listener = () => undefined;
        };
      },
      setUndo: () => undefined,
      setNav: () => undefined,
      setGo: () => undefined,
    },
  };
}

it("on Work, coming back while its starts draw late, Return on a rail chat opens that chat and starts nothing", async () => {
  const engine = new FakeEngine();
  engine.skills.entries = AREAS.flatMap((area) => area.starters.map((s) => engineSkill(s.skill)));
  // The fake engine's own identifier for the user. allow-word: rep
  engine.rep.mailbox = { provider: "google", address: "jordan@acme.com" } as never; // allow-word: rep
  engine.seed(
    "acme",
    [
      ["rep", "How is Acme doing?"],
      ["atlas", "Acme renews in March."],
    ],
    "Acme",
  );
  engine.handlers["campaign.list"] = (_params, { answer }) =>
    answer({
      campaigns: [
        {
          id: "a",
          revision: 1,
          status: "running",
          origin_task_id: "task-a",
          session_id: "chat-a",
          plan: { name: "Campaign a" },
          skill_versions: {},
          progress: { sent: 120, replied: 9 },
          blockers: [],
          created_at: 1,
          updated_at: 1,
        } as unknown as CampaignView,
      ],
    });
  const { send, menu } = fakeMenu();
  const clients = vi.spyOn(QueryClient.prototype, "mount");
  const { user } = await openMainWindow({ engine, bridge: { menu } });
  const queries = clients.mock.contexts.at(-1) as QueryClient;
  clients.mockRestore();
  await railTo(user, "Sales");
  const page = within(await screen.findByRole("region", { name: "Sales" }));
  const start = await page.findByRole("button", { name: "A note to someone you know" });
  act(() => start.focus());
  await railTo(user, "Calendar");
  await waitFor(() => expect(screen.queryByRole("region", { name: "Sales" })).toBeNull());
  const answers: (() => void)[] = [];
  const list = engine.handlers["skill.list"];
  engine.handlers["skill.list"] = (params, exchange) =>
    void answers.push(() => list(params, exchange));
  act(() => queries.removeQueries({ queryKey: ["skills"] }));
  send("back");
  await screen.findByRole("region", { name: "Sales" });
  await waitFor(() => expect(document.activeElement).toBe(screen.getByRole("main")));
  expect(screen.queryByRole("button", { name: "A note to someone you know" })).toBeNull();
  const chats = engine.stored.listed().length;
  const sent = engine.calls.filter((call) => call === "prompt.submit").length;
  const row = within(screen.getByRole("navigation", { name: "Atlas" })).getByRole("button", {
    name: "Acme",
  });
  act(() => row.focus());
  await waitFor(() => expect(answers).not.toHaveLength(0));
  act(() => {
    for (const answer of answers) answer();
  });
  await screen.findByRole("button", { name: "A note to someone you know" });
  await frame();
  await user.keyboard("{Enter}");
  expect(await within(sessionLog()).findByText("Acme renews in March.")).toBeVisible();
  expect(engine.stored.listed()).toHaveLength(chats);
  expect(engine.calls.filter((call) => call === "prompt.submit")).toHaveLength(sent);
  expect(screen.getByRole("textbox", { name: "Message Atlas" })).toHaveValue("");
});
