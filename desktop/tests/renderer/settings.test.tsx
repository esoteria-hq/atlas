// Settings, account and updates (ported from old Atlas SettingsScreen.tsx and its parts).
import { screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { FakeKeys } from "./fake-keys";
import { defaultKeys } from "../../src/shared/keys";
import { RPC_ERROR_CODES } from "../../src/contract/generated";
import { DONE_BEFORE, EngineError, UNSURE } from "../../src/shared/engine-client";
import { shownTabs, TABS } from "../../src/renderer/app/settings/settings-parts";
import { FakeSettings, FakeUpdates, NO_UPDATER } from "./fake-settings";
import { FakeAccount } from "./fake-bridge";
import { FakeEngine } from "./fake-engine";
import { openMainWindow, railTo, statuses } from "./open-main-window";

const NOW = new Date(2026, 9, 9, 9, 30);

async function openSettings(
  fake = new FakeSettings(),
  options: Parameters<typeof openMainWindow>[0] = {},
) {
  const page = await openMainWindow({
    ...options,
    sources: { ...fake.sources, ...options.sources },
  });
  await railTo(page.user, "Settings");
  await screen.findByRole("heading", { level: 1, name: "Settings" });
  return { ...page, fake };
}

const tabs = () => screen.getByRole("navigation", { name: "Settings" });
const toTab = async (user: Awaited<ReturnType<typeof openSettings>>["user"], tab: string) =>
  user.click(within(tabs()).getByRole("button", { name: tab }));
const rail = () => screen.getByRole("navigation", { name: "Atlas" });

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(NOW);
});
afterEach(() => vi.useRealTimers());

const listed = () =>
  [...tabs().children]
    .filter((el) => el.tagName === "BUTTON" || el.className.includes("h-px"))
    .map((key) => (key.tagName === "BUTTON" ? key.textContent : "—"));
const drawn = () =>
  TABS.map(([, label]) => label).filter((label) => screen.queryByRole("region", { name: label }));

describe("Settings", () => {
  it("lists Account, Auto-review, What Atlas brings, Voice & keys, Billing, Invite, Models, Coding, Skills, Safety & spend, Vault, Privacy, This Mac and Where Atlas runs, then Updates and Tell us behind a line", async () => {
    await openSettings();
    expect(listed()).toEqual([
      "Account",
      "Auto-review",
      "What Atlas brings",
      "Voice & keys",
      "Billing",
      "Invite",
      "Models",
      "Coding",
      "Skills",
      "Safety & spend",
      "Vault",
      "Privacy",
      "This Mac",
      "Where Atlas runs",
      "—",
      "Updates",
      "Tell us",
    ]);
    for (const key of within(tabs()).getAllByRole("button"))
      expect(key.querySelector("svg")).not.toBeNull();
    expect(within(tabs()).getByRole("button", { name: "Account" })).toHaveAttribute(
      "aria-current",
      "page",
    );
  });

  it("leaves This Mac out on Windows", async () => {
    await openSettings(new FakeSettings(), { platform: "win32" });
    expect(listed()).not.toContain("This Mac");
    expect(listed()).toContain("Voice & keys");
  });

  it("leaves Voice & keys, This Mac, Where Atlas runs and Updates out at the website, keeping Models and Tell us", async () => {
    await openSettings(new FakeSettings(), { platform: "web" });
    expect(listed()).toEqual([
      "Account",
      "Auto-review",
      "What Atlas brings",
      "Billing",
      "Invite",
      "Models",
      "Coding",
      "Skills",
      "Safety & spend",
      "Vault",
      "Privacy",
      "—",
      "Tell us",
    ]);
  });

  it("shows one section at a time under its own title, level with Settings, with no intro sentence", async () => {
    const { user } = await openSettings();
    for (const [, label] of shownTabs(false)) {
      await toTab(user, label);
      const section = await screen.findByRole("region", { name: label });
      const heading = within(section).getByRole("heading", { level: 2 });
      expect(heading).toHaveTextContent(label);
      expect(heading).not.toHaveClass("sr-only");
      expect(section.firstElementChild?.contains(heading)).toBe(true);
      expect(heading.nextElementSibling?.tagName).not.toBe("P");
      expect(drawn()).toEqual([label]);
      expect(within(tabs()).getByRole("button", { name: label })).toHaveAttribute(
        "aria-current",
        "page",
      );
    }
    expect(screen.queryByText("Who you are, and the devices you're signed in on.")).toBeNull();
  });

  it("Voice & keys: the Dictate key and how it's pressed", async () => {
    const { user } = await openSettings();
    await toTab(user, "Voice & keys");
    const dictate = screen.getByRole("region", { name: "Dictate" });
    expect(within(dictate).getByText("fn")).toBeInTheDocument();
    expect(within(dictate).getByText("Types what you say into any app.")).toBeInTheDocument();
  });

  it("on Windows the Dictate key is Right Ctrl", async () => {
    const { user } = await openSettings(new FakeSettings(), { platform: "win32" });
    await toTab(user, "Voice & keys");
    expect(
      within(screen.getByRole("region", { name: "Dictate" })).getByText("Right Ctrl"),
    ).toBeInTheDocument();
  });

  it("Voice & keys shows the Talk to Atlas key before Dictate's, and how it is pressed", async () => {
    const { user } = await openSettings();
    await toTab(user, "Voice & keys");
    const talk = screen.getByRole("region", { name: "Talk to Atlas" });
    expect(within(talk).getByText("⌥Space")).toBeInTheDocument();
    expect(within(talk).getByText("Ask or tell Atlas anything.")).toBeInTheDocument();
    const dictate = screen.getByRole("region", { name: "Dictate" });
    expect(talk.compareDocumentPosition(dictate) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });

  it("keeps the voice rows concise with mode help available to screen readers", async () => {
    const { user } = await openSettings();
    await toTab(user, "Voice & keys");
    const talk = screen.getByRole("region", { name: "Talk to Atlas" });
    expect(
      within(talk).getByRole("radiogroup", { name: "How Talk to Atlas is pressed" }),
    ).toHaveAccessibleDescription("Hold and ask, or tap to start and tap again to stop.");
    expect(talk).not.toHaveTextContent("Turn off the morning brief");
  });

  it("Privacy's What Atlas knows and What Atlas did open their pages", async () => {
    const { user } = await openSettings();
    await toTab(user, "Privacy");
    const knows = screen.getByText("What Atlas knows").closest("li");
    if (!knows) throw new Error("What Atlas knows has no row");
    await user.click(within(knows).getByRole("button", { name: "Open" }));
    expect(
      await screen.findByRole("heading", { level: 1, name: "What Atlas knows" }),
    ).toBeInTheDocument();
  });

  it("on Windows the Talk to Atlas key is Alt+Shift+Space", async () => {
    const keys = new FakeKeys();
    keys.choices = defaultKeys("win32");
    const { user } = await openSettings(new FakeSettings(), { platform: "win32", keys });
    await toTab(user, "Voice & keys");
    expect(
      within(screen.getByRole("region", { name: "Talk to Atlas" })).getByText("Alt+Shift+Space"),
    ).toBeInTheDocument();
  });

  it("Privacy: Export saves chats and what Atlas knows to Downloads; Forget everything asks first", async () => {
    const saved: string[] = [];
    const { user, fake } = await openSettings(new FakeSettings(), {
      bridge: {
        files: {
          saveToDownloads: async (name: string) => {
            saved.push(name);
            return `/Users/you/Downloads/${name}`;
          },
        },
      },
    });
    await toTab(user, "Privacy");
    await user.click(screen.getByRole("button", { name: "Export everything" }));
    await waitFor(() =>
      expect(statuses()).toContain(
        "Downloaded atlas-export-2026-10-09.json: every chat and what Atlas knows.",
      ),
    );
    expect(saved).toEqual(["atlas-export-2026-10-09.json"]);

    await user.click(screen.getByRole("button", { name: "Forget everything" }));
    let drawer = screen.getByRole("dialog", { name: "Forget everything?" });
    await user.click(within(drawer).getByRole("button", { name: "Keep everything" }));
    expect(screen.queryByRole("dialog")).toBeNull();
    await user.click(screen.getByRole("button", { name: "Forget everything" }));
    drawer = screen.getByRole("dialog", { name: "Forget everything?" });
    expect(
      within(drawer).getByText(
        "Atlas deletes every chat you've had with it, what it knows about you and your Rolodex, now. This can't be undone.",
      ),
    ).toBeInTheDocument();
    expect(
      within(drawer).getByText(
        /^People who asked not to be written to, or you left out, stay Left out/,
      ),
    ).toBeInTheDocument();
    await user.click(within(drawer).getByRole("button", { name: "Forget everything" }));
    await waitFor(() =>
      expect(statuses()).toContain(
        "Forgotten: 12 chats and what Atlas knew. Atlas kept 2 people Left out by their address alone, so it never writes to them.",
      ),
    );
    expect(fake.calls).toEqual(["export", "forget"]);
  });

  const PARTLY =
    "Atlas stopped partway through forgetting, so some or all of it may be gone. Press Forget everything again to finish.";

  it("Privacy: Forget everything says nothing was deleted only when Atlas turned it down before it began", async () => {
    let failure: unknown;
    const { user } = await openSettings(new FakeSettings(), {
      sources: {
        forgetEverything: async () => {
          throw failure;
        },
      },
    });
    await toTab(user, "Privacy");
    await user.click(screen.getByRole("button", { name: "Forget everything" }));
    const drawer = screen.getByRole("dialog", { name: "Forget everything?" });
    const pressed = async (error: unknown, says: string) => {
      failure = error;
      await user.click(within(drawer).getByRole("button", { name: "Forget everything" }));
      await waitFor(() => expect(within(drawer).getByRole("alert").textContent).toBe(says));
    };

    await pressed(
      new EngineError(null, "Lost the connection to Atlas."),
      "Lost the connection to Atlas while it was forgetting, so some or all of it may be gone. Press Forget everything again to finish.",
    );
    await pressed(
      new EngineError(RPC_ERROR_CODES.INTERNAL_ERROR, "Atlas hit an internal error."),
      PARTLY,
    );
    await pressed(new EngineError(RPC_ERROR_CODES.ALREADY_ANSWERED, DONE_BEFORE), DONE_BEFORE);
    await pressed(new EngineError(RPC_ERROR_CODES.OUTCOME_UNKNOWN, UNSURE), PARTLY);
    const notSignedOut =
      "Atlas forgot everything else. Claude Code didn't sign out of the Claude account you signed in to for Atlas alone, so it may still be signed in: Atlas can't find Claude Code on this computer. Install it again. Run Forget everything again to finish.";
    await pressed(new EngineError(RPC_ERROR_CODES.NOT_FINISHED, notSignedOut), notSignedOut);
    expect(statuses().join(" ")).not.toContain(notSignedOut);

    await pressed(
      new EngineError(
        RPC_ERROR_CODES.NOTHING_CHANGED,
        "Forget everything is already in progress. Try again shortly.",
      ),
      "Forget everything is already in progress. Try again shortly. Nothing was deleted.",
    );
    await pressed(
      new EngineError(
        RPC_ERROR_CODES.NOTHING_CHANGED,
        "A memory file can't be read, so neither was emptied.",
      ),
      "A memory file can't be read, so neither was emptied. Nothing was deleted.",
    );
    await pressed(
      new EngineError(
        RPC_ERROR_CODES.INVALID_PARAMS,
        "Atlas turned this down before it restarted, and nothing changed. Ask again to try it afresh.",
      ),
      "Atlas could not forget that. Nothing was deleted.",
    );
  });

  it("Account: the name edits in place, the mailbox under it, and the devices signed in", async () => {
    const fake = new FakeSettings();
    fake.devices = [
      {
        id: "mac",
        name: "MacBook Pro",
        model: "MacBook Pro · Apple M4",
        kind: "laptop",
        lastSeen: new Date(2026, 9, 9, 9, 28).toISOString(),
        here: true,
      },
      {
        id: "phone",
        name: "iPhone",
        model: null,
        kind: "phone",
        lastSeen: new Date(2026, 9, 8, 16, 10).toISOString(),
        here: false,
      },
    ];
    const { user } = await openSettings(fake, {
      sources: {
        mailAccount: async () => ({ provider: "google", account: "dana@whitfieldfreight.com" }),
      },
    });
    await toTab(user, "Account");
    const name = await screen.findByRole("textbox", { name: "Name" });
    expect(name).toHaveValue("Dana Whitfield");
    const you = screen.getByRole("region", { name: "You" });
    expect(you).toHaveTextContent("DW");
    expect(within(you).getByText("dana@whitfieldfreight.com")).toBeInTheDocument();

    expect(name).not.toHaveAttribute("placeholder");
    const signedIn = screen.getByRole("region", { name: "Devices" });
    const mac = within(signedIn).getByRole("article", { name: "MacBook Pro" });
    expect(mac).toHaveTextContent(/MacBook Pro.*This device/);
    expect(within(signedIn).getByRole("article", { name: "iPhone" })).toHaveTextContent(
      "Last seen yesterday 4:10 pm",
    );

    await user.clear(name);
    await user.type(name, "Dana W.{Enter}");
    await waitFor(() => expect(statuses()).toContain("Saved. You're Dana W. across Atlas."));
    expect(
      await within(rail()).findByRole("button", { name: "Dana W., account and settings" }),
    ).toBeInTheDocument();
    expect(fake.calls).toEqual(["rename Dana W."]);
  });

  it("Account keeps no Time zone, Business address or Sign out everywhere else", async () => {
    const fake = new FakeSettings();
    fake.devices = [
      {
        id: "mac",
        name: "MacBook Pro",
        model: null,
        kind: "laptop",
        lastSeen: NOW.toISOString(),
        here: true,
      },
      {
        id: "mini",
        name: "Mac mini",
        model: null,
        kind: "desktop",
        lastSeen: new Date(2026, 9, 8, 16, 10).toISOString(),
        here: false,
        signedInAs: "dana@whitfieldfreight.com",
      },
    ];
    const { user } = await openSettings(fake);
    await toTab(user, "Account");
    const account = await screen.findByRole("region", { name: "Account" });
    await within(account).findByRole("button", { name: "Sign out Mac mini" });
    expect(within(account).queryByText("Time zone")).toBeNull();
    expect(within(account).queryByRole("region", { name: "Business address" })).toBeNull();
    expect(within(account).queryByRole("textbox", { name: "Company" })).toBeNull();
    expect(within(account).queryByRole("button", { name: "Sign out everywhere else" })).toBeNull();
    expect(within(account).getByRole("button", { name: "Sign out of Atlas" })).toBeInTheDocument();
  });

  it("a name over 60 characters isn't saved, and Escape keeps the old one", async () => {
    const { user, fake } = await openSettings();
    await toTab(user, "Account");
    const name = await screen.findByRole("textbox", { name: "Name" });
    await user.clear(name);
    await user.type(name, "x".repeat(70));
    expect(name).toHaveValue("x".repeat(60));
    expect(screen.getByText("Names can be up to 60 characters.")).toBeInTheDocument();
    await user.keyboard("{Escape}");
    expect(name).toHaveValue("Dana Whitfield");
    expect(fake.calls).toEqual([]);
  });

  it("Sign out asks first, then leads to the Signed out page", async () => {
    const gateway = new FakeAccount({
      email: "dana@whitfieldfreight.com",
      signed_in_with: "google",
      devices: [],
      shared_key: false,
      mac_app: null,
    });
    const { user, fake } = await openSettings(undefined, { bridge: { account: gateway.bridge } });
    await toTab(user, "Account");
    await user.click(await screen.findByRole("button", { name: "Sign out of Atlas" }));
    let drawer = screen.getByRole("dialog", { name: "Sign out of Atlas?" });
    expect(
      within(drawer).getByText(
        "Atlas stops working on this computer until esoteria signs it back in. Your other computers stay signed in, and your data stays.",
      ),
    ).toBeInTheDocument();
    await user.click(within(drawer).getByRole("button", { name: "Stay signed in" }));
    expect(fake.calls).toEqual([]);

    await user.click(screen.getByRole("button", { name: "Sign out of Atlas" }));
    drawer = screen.getByRole("dialog", { name: "Sign out of Atlas?" });
    await user.click(within(drawer).getByRole("button", { name: "Sign out" }));
    expect(
      await screen.findByRole("heading", { name: "This computer is signed out." }),
    ).toBeInTheDocument();
    expect(fake.calls).toEqual(["sign out"]);
  });

  it("on an engine no gateway fronts, Sign out says it signs out every computer and how to sign back in", async () => {
    const { user } = await openSettings(undefined, {
      bridge: { account: new FakeAccount(null).bridge },
    });
    await toTab(user, "Account");
    await user.click(await screen.findByRole("button", { name: "Sign out of Atlas" }));
    const drawer = screen.getByRole("dialog", { name: "Sign out of Atlas?" });
    expect(drawer).toHaveTextContent(
      "This signs out every computer that uses this Atlas, this one too. To sign back in, run atlas setup on this Mac. Your chats, what Atlas knows and your connections stay.",
    );
  });

  it("with the gateway out of reach, Sign out says what it says for a computer Esoteria signs in", async () => {
    const gateway = new FakeAccount(null);
    gateway.accountFails = true;
    const { user } = await openSettings(undefined, { bridge: { account: gateway.bridge } });
    await toTab(user, "Account");
    await user.click(await screen.findByRole("button", { name: "Sign out of Atlas" }));
    const drawer = screen.getByRole("dialog", { name: "Sign out of Atlas?" });
    expect(drawer).toHaveTextContent(
      "Atlas stops working on this computer until esoteria signs it back in. Your other computers stay signed in, and your data stays.",
    );
  });

  it("the account menu's account line opens Account", async () => {
    const { user } = await openMainWindow({ sources: new FakeSettings().sources });
    await user.click(
      await within(rail()).findByRole("button", { name: "Dana Whitfield, account and settings" }),
    );
    const menu = await screen.findByRole("menu", { name: "Account and settings" });
    await user.click(within(menu).getByRole("menuitem", { name: /^Account/ }));
    expect(await screen.findByRole("textbox", { name: "Name" })).toBeInTheDocument();
    expect(within(tabs()).getByRole("button", { name: "Account" })).toHaveAttribute(
      "aria-current",
      "page",
    );
  });

  it("a new section opens at its top, wherever the last one was scrolled", async () => {
    const { user } = await openSettings();
    const page = tabs().closest("main");
    if (!page) throw new Error("Settings sits in no page");
    const scrolls: unknown[] = [];
    page.scrollTo = ((options: ScrollToOptions) => scrolls.push(options)) as typeof page.scrollTo;
    await toTab(user, "Privacy");
    expect(scrolls.at(-1)).toEqual({ top: 0 });
  });

  it("⌘K finds each Settings tab", async () => {
    const { user } = await openMainWindow({ sources: new FakeSettings().sources });
    await user.keyboard("{Meta>}k{/Meta}");
    await user.type(screen.getByRole("combobox", { name: "Search" }), "privacy");
    await user.keyboard("{Enter}");
    expect(await screen.findByRole("heading", { level: 1, name: "Settings" })).toBeInTheDocument();
    expect(within(tabs()).getByRole("button", { name: "Privacy" })).toHaveAttribute(
      "aria-current",
      "page",
    );
  });

  it("⌘K leaves out hosted and Mac-only Settings tabs on a Self-hosted Linux Atlas", async () => {
    const engine = new FakeEngine();
    const { user } = await openMainWindow({
      engine,
      sources: new FakeSettings().sources,
      server: { serverUrl: "http://127.0.0.1:8700", token: "dev", selfHosted: true },
      platform: "linux",
    });
    await user.keyboard("{Control>}k{/Control}");
    const box = screen.getByRole("combobox", { name: "Search" });
    for (const hidden of ["billing", "invite", "this mac"]) {
      await user.clear(box);
      await user.type(box, hidden);
      await waitFor(() =>
        expect(screen.queryByRole("option", { name: new RegExp(`^${hidden}\\b`, "i") })).toBeNull(),
      );
    }
    await user.clear(box);
    await user.type(box, "language");
    expect(await screen.findByRole("option", { name: /Models/ })).toBeInTheDocument();
  });

  it("an Atlas that keeps no settings offers no control that would only fail", async () => {
    const { user } = await openMainWindow({ sources: { settings: async () => null } });
    await railTo(user, "Settings");
    await toTab(user, "Privacy");
    expect(await screen.findByText("What Atlas knows")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Export everything" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Forget everything" })).toBeNull();
    await toTab(user, "Account");
    expect(
      await screen.findByText(
        "No device has checked in yet. Each one shows here the first time it does.",
      ),
    ).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Sign out of Atlas" })).toBeNull();
  });

  it("Privacy keeps only what does something: no Yours alone or Recording meetings row", async () => {
    const { user } = await openSettings();
    await toTab(user, "Privacy");
    const privacy = await screen.findByRole("region", { name: "Privacy" });
    await within(privacy).findByRole("button", { name: "Export everything" });
    expect(within(privacy).getByText("What Atlas knows")).toBeInTheDocument();
    expect(within(privacy).getByText("Activity")).toBeInTheDocument();
    for (const gone of ["Yours alone", "Recording meetings", "Asks every time"])
      expect(within(privacy).queryByText(gone)).toBeNull();
    expect(within(privacy).queryByText(/Kept in your own Atlas/)).toBeNull();
    expect(privacy.querySelector('[data-ui-anchor="where-data-lives"]')).toBeNull();
  });

  it("has no Alerts tab and no row only saying Atlas notifies you", async () => {
    const { user } = await openSettings();
    expect(within(tabs()).queryByRole("button", { name: "Alerts" })).toBeNull();
    for (const [, label] of shownTabs(false)) {
      await toTab(user, label);
      await screen.findByRole("region", { name: label });
      expect(screen.queryByText("When Atlas needs you")).toBeNull();
      expect(screen.queryByText("Always on")).toBeNull();
    }
  });
});

describe("updates", () => {
  it("Updates says the version, and a build that can't check says so", async () => {
    const updates = new FakeUpdates();
    const { user } = await openSettings(new FakeSettings(), { bridge: updates.bridge });
    await toTab(user, "Updates");
    expect(await screen.findByText("Atlas 0.4.2")).toBeInTheDocument();
    expect(screen.getByText("This build can't check for updates from here.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Update" })).toBeNull();
  });

  it("Updates says a ready newer build, beside the rail's card", async () => {
    const updates = new FakeUpdates({
      ...NO_UPDATER,
      latest: "0.5.0",
      available: true,
      checks: true,
      canUpdate: true,
      phase: "ready",
    });
    const { user } = await openSettings(new FakeSettings(), { bridge: updates.bridge });
    await toTab(user, "Updates");
    expect(await screen.findByText("Atlas 0.5.0 is available")).toBeInTheDocument();
    expect(within(screen.getByRole("banner")).queryByText(/0\.5\.0/)).toBeNull();
  });

  it("an install that can't start says why, and offers it again", async () => {
    const updates = new FakeUpdates({
      ...NO_UPDATER,
      latest: "0.5.0",
      available: true,
      checks: true,
      canUpdate: true,
      phase: "ready",
    });
    updates.refusal = "The update could not start.";
    const { user } = await openSettings(new FakeSettings(), { bridge: updates.bridge });
    await toTab(user, "Updates");
    const tab = within(await screen.findByRole("region", { name: "Updates" }));
    await user.click(await tab.findByRole("button", { name: "Restart to update" }));
    expect(await tab.findByText("The update could not start.")).toBeInTheDocument();
    expect(tab.getByRole("button", { name: "Try again" })).toBeEnabled();
  });

  it("an app too old for the server takes the window until it updates", async () => {
    const updates = new FakeUpdates();
    const { user } = await openMainWindow({ bridge: updates.bridge });
    expect(screen.queryByRole("alertdialog")).toBeNull();
    updates.push({
      ...NO_UPDATER,
      latest: "0.5.0",
      available: true,
      tooOld: true,
      checks: true,
      canUpdate: true,
      phase: "ready",
    });
    const block = await screen.findByRole("alertdialog", { name: "Update ready" });
    expect(
      within(block).getByText(
        "This version (0.4.2) is older than your Atlas can talk to; it needs 0.5.0. Nothing is lost.",
      ),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("navigation", { name: "Atlas", hidden: true }).closest("[inert]"),
    ).not.toBeNull();
    await user.click(within(block).getByRole("button", { name: "Restart to update" }));
    expect(updates.installs).toBe(1);
  });

  it("an app 14 days old takes the window once a newer build is out, and says so", async () => {
    const updates = new FakeUpdates();
    await openMainWindow({ bridge: updates.bridge });
    updates.push({
      ...NO_UPDATER,
      latest: "0.5.0",
      available: true,
      tooOld: true,
      tooOldBecause: "age",
      checks: true,
      canUpdate: true,
      phase: "ready",
    });
    const block = await screen.findByRole("alertdialog", { name: "Update ready" });
    expect(
      within(block).getByText(
        "This version (0.4.2) is more than 14 days old, and Atlas 0.5.0 is out. Nothing is lost.",
      ),
    ).toBeInTheDocument();
  });

  it("an answer that didn't reach the server never takes the notice down", async () => {
    const updates = new FakeUpdates();
    await openMainWindow({ bridge: updates.bridge });
    const tooOld = { ...NO_UPDATER, latest: "0.5.0", available: true, tooOld: true, checks: true };
    updates.push(tooOld);
    expect(
      await screen.findByRole("alertdialog", { name: "Update Atlas to keep going" }),
    ).toBeInTheDocument();
    updates.push({ ...NO_UPDATER, checks: true });
    await waitFor(() =>
      expect(
        screen.getByRole("alertdialog", { name: "Update Atlas to keep going" }),
      ).toBeInTheDocument(),
    );
  });
});

describe("download readiness", () => {
  it("shows download progress without offering a restart before the payload is ready", async () => {
    const updates = new FakeUpdates({
      ...NO_UPDATER,
      latest: "0.5.0",
      available: true,
      checks: true,
      canUpdate: true,
      phase: "downloading",
      progress: 50,
    });
    const { user } = await openSettings(new FakeSettings(), { bridge: updates.bridge });
    await toTab(user, "Updates");
    expect(await screen.findByText("Downloading Atlas 0.5.0: 50%.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Restart to update" })).toBeNull();
  });
  it("shows the actual minimum and permits a ready update while the engine is offline", async () => {
    const updates = new FakeUpdates({
      ...NO_UPDATER,
      latest: "0.6.0",
      minVersion: "0.5.0",
      available: true,
      tooOld: true,
      checks: true,
      canUpdate: true,
      phase: "ready",
    });
    const { user, engine } = await openMainWindow({ bridge: updates.bridge });
    engine.refusing = true;
    engine.drop();
    const block = await screen.findByRole("alertdialog");
    expect(within(block).getByText(/it needs 0.5.0/)).toBeInTheDocument();
    await user.click(within(block).getByRole("button", { name: "Restart to update" }));
    expect(updates.installs).toBe(1);
  });

  it("an update still downloading shows its progress and waits to restart", async () => {
    const updates = new FakeUpdates();
    await openMainWindow({ bridge: updates.bridge });
    updates.push({
      ...NO_UPDATER,
      latest: "0.5.0",
      available: true,
      tooOld: true,
      tooOldBecause: "age",
      checks: true,
      canUpdate: true,
      phase: "downloading",
      progress: 64,
    });
    const block = await screen.findByRole("alertdialog", { name: "Getting Atlas 0.5.0 ready" });
    expect(within(block).getByRole("progressbar", { name: "Update" })).toHaveAttribute(
      "aria-valuenow",
      "64",
    );
    expect(within(block).getByText("Atlas 0.5.0 · 64%")).toBeInTheDocument();
    expect(within(block).getByRole("button", { name: "Downloading…" })).toBeDisabled();
    expect(within(block).queryByRole("button", { name: "Restart to update" })).toBeNull();
  });

  it("draws the update's bar in plum only while it moves", async () => {
    const updates = new FakeUpdates();
    await openMainWindow({ bridge: updates.bridge });
    const fillIn = async (
      phase: "downloading" | "ready" | "idle" | "failed",
      progress: number | null,
    ) => {
      updates.push({
        ...NO_UPDATER,
        latest: "0.5.0",
        available: true,
        tooOld: true,
        tooOldBecause: "age",
        checks: true,
        canUpdate: true,
        phase,
        progress,
      });
      const block = await screen.findByRole("alertdialog");
      const bar = within(block).getByRole("progressbar", { name: "Update" });
      await waitFor(() =>
        expect(bar).toHaveAttribute(
          "aria-valuenow",
          phase === "ready" ? "100" : String(progress ?? 0),
        ),
      );
      const fill = bar.querySelector<HTMLElement>("[data-fill]");
      return { fill: fill?.dataset.fill, width: fill?.style.width };
    };
    expect(await fillIn("downloading", 64)).toEqual({ fill: "bg-work", width: "64%" });
    expect(await fillIn("ready", null)).toEqual({ fill: "bg-ink", width: "100%" });
    expect(await fillIn("idle", null)).toEqual({ fill: "bg-ink", width: "0%" });
    expect(await fillIn("failed", null)).toEqual({ fill: "bg-warn", width: "0%" });
  });

  it("Updates tab offers Move to Applications when moveRequired and Stop and update while waiting", async () => {
    const moveUpdates = new FakeUpdates({
      ...NO_UPDATER,
      latest: "0.5.0",
      available: true,
      checks: true,
      canUpdate: true,
      phase: "ready",
      moveRequired: true,
    });
    const first = await openSettings(new FakeSettings(), { bridge: moveUpdates.bridge });
    await toTab(first.user, "Updates");
    const tab = within(await screen.findByRole("region", { name: "Updates" }));
    expect(tab.getByText("Move Atlas to Applications to update")).toBeInTheDocument();
    await first.user.click(tab.getByRole("button", { name: "Move to Applications" }));
    expect(moveUpdates.moves).toBe(1);

    moveUpdates.push({
      ...NO_UPDATER,
      latest: "0.5.0",
      available: true,
      checks: true,
      canUpdate: true,
      phase: "waiting",
      moveRequired: false,
    });
    expect(await tab.findByText("Waiting for active work to finish…")).toBeInTheDocument();
    await first.user.click(tab.getByRole("button", { name: "Stop and update" }));
    expect(moveUpdates.stopAndInstalls).toBe(1);
  });

  it("TooOld takeover offers Move to Applications when moveRequired and Stop and update while waiting", async () => {
    const updates = new FakeUpdates({
      ...NO_UPDATER,
      latest: "0.5.0",
      available: true,
      tooOld: true,
      checks: true,
      canUpdate: true,
      phase: "ready",
      moveRequired: true,
    });
    const { user } = await openMainWindow({ bridge: updates.bridge });
    const moveBlock = await screen.findByRole("alertdialog", {
      name: "Move Atlas to Applications",
    });
    expect(within(moveBlock).getByText("Move Atlas to Applications to update")).toBeInTheDocument();
    await user.click(within(moveBlock).getByRole("button", { name: "Move to Applications" }));
    expect(updates.moves).toBe(1);

    updates.push({
      ...NO_UPDATER,
      latest: "0.5.0",
      available: true,
      tooOld: true,
      checks: true,
      canUpdate: true,
      phase: "waiting",
      moveRequired: false,
    });
    const waitingBlock = await screen.findByRole("alertdialog", {
      name: "Waiting for active work",
    });
    expect(
      within(waitingBlock).getByText("Restarting once current work finishes…"),
    ).toBeInTheDocument();
    await user.click(within(waitingBlock).getByRole("button", { name: "Stop and update" }));
    expect(updates.stopAndInstalls).toBe(1);
  });
});
