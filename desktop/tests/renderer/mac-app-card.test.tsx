// An app permission card (`mac_app.use`) in a chat.
import { screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { ApprovalCard } from "../../src/contract/generated";
import { FakeEngine } from "./fake-engine";
import { FakeSettings } from "./fake-settings";
import { openMainWindow, settingsTo, cardOf } from "./open-main-window";
import { engineDoes, messageBox } from "./open-session";

const ASKING: ApprovalCard = {
  id: "card-numbers",
  session_id: "session-1",
  kind: "mac_app.use",
  account: "Your Mac",
  summary: "Atlas can see Numbers and click and type in it",
  heading: "Let Atlas use Numbers on your Mac?",
  status: "pending",
  edited: false,
  problem: null,
  link: null,
  email: null,
  calendar: null,
  request: null,
  slack: null,
  note: null,
  text_message: null,
  crm: null,
  browser: null,
  finance: null,
  purchase: null,
  spend: null,
  app_action: null,
  app_launch: null,
  campaign: null,
  mac_app: { app: "Numbers" },
  proposed_at: 1_791_558_000,
  click_only: false,
  yes_word: "Allow",
  no_word: "Don't allow",
  always_allow: true,
  place: "chat",
  category: "answer",
};

const card = () => screen.getByRole("region", { name: cardOf(ASKING.summary) });

async function asked() {
  const engine = new FakeEngine();
  const { user } = await openMainWindow({ engine });
  await user.type(messageBox(), "Total the Q4 column in my Numbers sheet{Enter}");
  const run = await engine.nextRun();
  await engineDoes(() => {
    run.proposeCard("call-1", { ...structuredClone(ASKING), session_id: run.sessionId });
    run.complete("");
  });
  await screen.findByRole("region", { name: cardOf(ASKING.summary) });
  return { engine, user, run };
}

describe("an app permission card", () => {
  it("asks to use the app on the Mac, with its note left of Don't allow, Always allow and Allow", async () => {
    await asked();

    expect(within(card()).getByRole("heading")).toHaveTextContent(
      "Let Atlas use Numbers on your Mac?",
    );
    expect(card()).not.toHaveTextContent("Atlas can see Numbers and click and type in it");
    expect(card()).toHaveTextContent(/^Your Mac/);
    expect(within(card()).queryByText(/^In Your Mac$/)).toBeNull();
    expect(within(card()).getByText("Allow lasts for this request.")).toBeVisible();
    const keys = within(card())
      .getAllByRole("button")
      .map((key) => key.textContent);
    expect(keys.slice(-3)).toEqual(["Don't allow", "Always allow", "Allow"]);
    expect(within(card()).queryByRole("button", { name: "Not now" })).toBeNull();
  });

  it("asks to use a Linux app on your computer with Allow, Always allow, and Don't allow", async () => {
    const engine = new FakeEngine();
    const { user } = await openMainWindow({ engine, platform: "linux" });
    await user.type(messageBox(), "Check my LibreOffice Calc sheet{Enter}");
    const run = await engine.nextRun();
    const linuxCard: ApprovalCard = {
      ...structuredClone(ASKING),
      id: "card-calc",
      session_id: run.sessionId,
      account: "Your computer",
      summary: "Atlas can see LibreOffice Calc and click and type in it",
      heading: "Let Atlas use LibreOffice Calc on your computer?",
      mac_app: { app: "LibreOffice Calc" },
    };
    await engineDoes(() => {
      run.proposeCard("call-linux", linuxCard);
      run.complete("");
    });

    const region = await screen.findByRole("region", { name: cardOf(linuxCard.summary) });
    expect(within(region).getByRole("heading")).toHaveTextContent(
      "Let Atlas use LibreOffice Calc on your computer?",
    );
    expect(region).toHaveTextContent(/^Your computer/);
    const keys = within(region)
      .getAllByRole("button")
      .map((key) => key.textContent);
    expect(keys.slice(-3)).toEqual(["Don't allow", "Always allow", "Allow"]);
  });

  it.each([
    ["Allow", "approve"],
    ["Always allow", "always_allow"],
    ["Don't allow", "dismiss"],
  ] as const)("sends %s as %s", async (key, decision) => {
    const { engine, user } = await asked();

    await user.click(within(card()).getByRole("button", { name: key }));

    await waitFor(() =>
      expect(engine.decisions.at(-1)).toMatchObject({
        approval_id: ASKING.id,
        decision,
        by: "pressed",
      }),
    );
  });

  it.each([
    ["Allowed", "success", { status: "sent" }],
    ["Always allowed", "success", { status: "sent", always_allowed: true }],
    ["Not allowed", "quiet", { status: "dismissed", decided_by: "pressed" }],
  ] as const)("once answered shrinks to %s", async (pill, tone, settled) => {
    const { engine, run } = await asked();

    await engineDoes(() => {
      const now = { ...structuredClone(ASKING), session_id: run.sessionId, ...settled };
      engine.cards.set(ASKING.id, now);
      engine.publish(run.sessionId, "approval.update", { card: structuredClone(now) });
    });

    const said = await within(card()).findByRole("status");
    const shown = said.querySelector("[data-tone]");
    expect(shown?.textContent).toBe(pill);
    expect(shown?.getAttribute("data-tone")).toBe(tone);
    expect(said).toHaveTextContent(engine.outcome(ASKING.id).detail ?? "");
    expect(within(card()).queryByRole("heading")).toBeNull();
  });
});

async function openSettings(engine: FakeEngine, platform = "darwin") {
  const page = await openMainWindow({ engine, platform, sources: new FakeSettings().sources });
  await settingsTo(page.user, "Auto-review");
  return page;
}

describe("Settings › Auto-review, apps on your Mac", () => {
  it("lists the apps the user always allows, and Remove makes Atlas ask again", async () => {
    const engine = new FakeEngine();
    engine.macAppGrants.allow("Numbers", "com.apple.iWork.Numbers");
    engine.macAppGrants.allow("Notes", "com.apple.Notes");
    const { user } = await openSettings(engine);

    const apps = await screen.findByRole("region", { name: cardOf("Apps on your Mac") });
    await within(apps).findByText("Numbers");
    expect(
      within(apps)
        .getAllByRole("listitem")
        .map((row) => row.textContent),
    ).toEqual([expect.stringContaining("Notes"), expect.stringContaining("Numbers")]);

    await user.click(within(apps).getByRole("button", { name: "Remove Numbers" }));

    await waitFor(() => expect(within(apps).queryByText("Numbers")).toBeNull());
    expect(engine.macAppGrants.removed).toEqual(["com.apple.iWork.Numbers"]);
  });

  it("says when there are none", async () => {
    const engine = new FakeEngine();
    await openSettings(engine);

    const apps = await screen.findByRole("region", { name: cardOf("Apps on your Mac") });
    expect(await within(apps).findByRole("listitem")).toHaveTextContent("Always allowedNone yet");
  });

  it("names the PC where a Windows app is the user's, on the website too", async () => {
    const engine = new FakeEngine();
    engine.macAppGrants.computer = "PC";
    engine.macAppGrants.allow("Notepad", "Notepad.exe");
    await openSettings(engine, "web");

    const apps = await screen.findByRole("region", { name: cardOf("Apps on your PC") });
    expect(await within(apps).findByText("Notepad")).toBeInTheDocument();
  });

  it("names neither where a Mac app and a Windows app are both the user's", async () => {
    const engine = new FakeEngine();
    engine.macAppGrants.computer = "computer";
    await openSettings(engine, "linux");

    expect(
      await screen.findByRole("region", { name: cardOf("Apps on your computer") }),
    ).toBeInTheDocument();
  });

  it("shows no apps where no Mac or Windows app is the user's, as on Linux", async () => {
    const engine = new FakeEngine();
    engine.macAppGrants.computer = null;
    await openSettings(engine, "linux");

    await waitFor(() => expect(engine.macAppGrants.reads).toBeGreaterThan(0));
    await waitFor(() => expect(screen.queryByRole("region", { name: cardOf(/^Apps/) })).toBeNull());
    expect(screen.getByRole("region", { name: cardOf("Texts") })).toBeInTheDocument();
  });
});
