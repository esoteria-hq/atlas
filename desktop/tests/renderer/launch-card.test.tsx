// The launch card, in the chat and on the Approvals page.
import { act, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type {
  AppLaunch,
  AppLaunchOutcome,
  ApprovalCard,
  CampaignSend,
} from "../../src/contract/generated";
import { FakeEngine } from "./fake-engine";
import { engineDoes, openSessionPage, openSettled } from "./open-session";
import { openMainWindow, railTo } from "./open-main-window";

const GERMANY: CampaignSend = {
  action: "launch",
  workspace: "Acme Outbound",
  campaign: "Atlas: Germany",
  status: "paused",
  people: 120,
  adding: [],
  left_out: [],
  emails: [
    {
      variants: [{ subject: "Carbon reporting at Werk", text: "Hi Anna,\nA quick question." }],
      then_wait_days: 3,
    },
    { variants: [{ subject: "", text: "Following up." }], then_wait_days: 0 },
  ],
  cc: [],
  bcc: [],
  sending_accounts: ["priya@acme-mail.com", "priya@acme-send.com"],
  schedule: ["Mon,Tue,Wed,Thu,Fri 09:00-17:00 Europe/Berlin"],
  daily_limit: 60,
  stop_on_reply: true,
  outcome: null,
};

const LAUNCH: ApprovalCard = {
  id: "card-1",
  session_id: "session-1",
  kind: "instantly.send",
  account: "Acme Outbound",
  summary: "Launch “Atlas: Germany” in Acme Outbound",
  status: "pending",
  lifecycle: { status: "pending" },
  edited: false,
  body: { kind: "instantly.send", campaign: GERMANY },
  proposed_at: 1_791_558_000,
  click_only: true,
  yes_word: "Launch",
  place: "approvals",
  category: "answer",
};

const ADDING: ApprovalCard = {
  ...LAUNCH,
  summary: "Add 2 people to “Atlas: Germany”, which is sending",
  body: {
    kind: "instantly.send",
    campaign: {
      ...GERMANY,
      action: "add_people",
      status: "active",
      people: 2,
      adding: ["lena@werk2.de", "jonas@werk3.de"],
      left_out: ["raj@werk9.de"],
    },
  },
};

const card = (summary = LAUNCH.summary) => screen.getByRole("region", { name: summary });

async function proposed(engine: FakeEngine, proposing: ApprovalCard = LAUNCH) {
  const opened = await openSessionPage(engine);
  await opened.user.type(opened.messageBox(), "Launch it{Enter}");
  const run = await engine.nextRun();
  await engineDoes(() => {
    run.toolStart("call-1", "instantly_launch", {});
    run.toolComplete("call-1", "instantly_launch", true, "Proposed: waiting for the rep.");
    run.proposeCard("call-1", { ...proposing, session_id: run.sessionId });
    run.complete("It's waiting for your approval.");
  });
  return { ...opened, run };
}

describe("the launch card", () => {
  it("shows how many people, the accounts, the schedule and the limit on one line, its emails under Details", async () => {
    const { user } = await proposed(new FakeEngine());

    expect(within(card()).getByRole("heading", { name: LAUNCH.summary })).toBeVisible();
    expect(card()).toHaveTextContent(
      "120 people · from priya@acme-mail.com, priya@acme-send.com · " +
        "Mon,Tue,Wed,Thu,Fri 09:00-17:00 Europe/Berlin · 60 a day",
    );
    expect(card()).not.toHaveTextContent("Workspace Acme Outbound");
    expect(within(card()).queryByRole("list", { name: "Emails" })).toBeNull();
    await user.click(within(card()).getByRole("button", { name: "Details" }));
    const emails = within(card()).getByRole("list", { name: "Emails" });
    const [first, second] = within(emails).getAllByRole("listitem");
    expect(first).toHaveTextContent("Carbon reporting at Werk");
    expect(first).toHaveTextContent("Hi Anna, A quick question.");
    expect(first).toHaveTextContent("Then waits 3 days");
    expect(second).toHaveTextContent("In the same thread");
    expect(second).toHaveTextContent("Following up.");
    expect(second).not.toHaveTextContent("Then waits");
  });

  it("shows every version of an email and everyone it is copied to", async () => {
    const versions: ApprovalCard = {
      ...LAUNCH,
      body: {
        kind: "instantly.send",
        campaign: {
          ...GERMANY,
          emails: [
            {
              variants: [
                { subject: "Carbon reporting at Werk", text: "Hi Anna," },
                { subject: "A question on carbon", text: "Hello Anna," },
              ],
              then_wait_days: 3,
            },
            { variants: [{ subject: "", text: "Following up." }], then_wait_days: 0 },
          ],
          cc: ["raj@acme.com"],
          bcc: ["log@acme-crm.com"],
        },
      },
    };
    const { user } = await proposed(new FakeEngine(), versions);

    expect(card()).toHaveTextContent("Copied to raj@acme.com");
    expect(card()).toHaveTextContent("Blind copied to log@acme-crm.com");
    await user.click(within(card()).getByRole("button", { name: "Details" }));
    const emails = within(card()).getByRole("list", { name: "Emails" });
    const [first] = within(emails).getAllByRole("listitem");
    expect(first).toHaveTextContent("Version A: Carbon reporting at Werk");
    expect(first).toHaveTextContent("Hi Anna,");
    expect(first).toHaveTextContent("Version B: A question on carbon");
    expect(first).toHaveTextContent("Hello Anna,");
  });

  it("warns that a launch sends nothing while someone the rep left out is in it", async () => {
    const leftOut: ApprovalCard = {
      ...LAUNCH,
      body: { kind: "instantly.send", campaign: { ...GERMANY, left_out: ["raj@werk9.de"] } },
    };
    await proposed(new FakeEngine(), leftOut);

    expect(card()).toHaveTextContent(
      "raj@werk9.de is in it, but you left them out: its yes sends nothing until you remove" +
        " them from the campaign in Instantly.",
    );
  });

  it("for a campaign from the rep's Atlas mailboxes, the warning names no supplier", async () => {
    const leftOut: ApprovalCard = {
      ...LAUNCH,
      body: {
        kind: "instantly.send",
        campaign: { ...GERMANY, atlas_mailboxes: true, left_out: ["raj@werk9.de"] },
      },
    };
    await proposed(new FakeEngine(), leftOut);

    expect(card()).toHaveTextContent(
      "raj@werk9.de is in it, but you left them out: its yes sends nothing while they are.",
    );
    expect(card()).not.toHaveTextContent(/instantly/i);
  });

  it("for a campaign from the user's Atlas mailboxes, names no supplier once it went either", async () => {
    const engine = new FakeEngine();
    const mailboxes: ApprovalCard = {
      ...LAUNCH,
      body: { kind: "instantly.send", campaign: { ...GERMANY, atlas_mailboxes: true } },
    };
    const { user } = await proposed(engine, mailboxes);
    expect(card()).toHaveTextContent(/^Campaign/);

    await user.click(within(card()).getByRole("button", { name: "Launch" }));
    await waitFor(() => expect(engine.decisions).toHaveLength(1));
    await engineDoes(() =>
      engine.settleCampaign("card-1", "sent", "Sending: “Atlas: Germany” is active."),
    );
    expect(card()).toHaveTextContent(/Launched|Sent|Sending/);
    expect(card()).not.toHaveTextContent(/instantly/i);
    await openSettled(card());
    expect(card()).not.toHaveTextContent(/instantly/i);
  });

  it("is approved or denied as it stands, with no Edit", async () => {
    await proposed(new FakeEngine());

    for (const name of ["Launch", "Deny"])
      expect(within(card()).getByRole("button", { name })).toBeEnabled();
    expect(within(card()).queryByRole("button", { name: "Edit" })).toBeNull();
  });

  it("adding people to a campaign that is sending names who is added and who was left out", async () => {
    await proposed(new FakeEngine(), ADDING);

    const shown = card(ADDING.summary);
    expect(shown).toHaveTextContent("Add 2 people to “Atlas: Germany”, which is sending");
    expect(shown).toHaveTextContent("They get its emails as soon as you say yes.");
    expect(shown).toHaveTextContent("Adding lena@werk2.de, jonas@werk3.de");
    expect(shown).toHaveTextContent("Left out raj@werk9.de");
  });

  it("says Launching… while it goes, then what Instantly says now, with no Done line", async () => {
    const engine = new FakeEngine();
    const { user } = await proposed(engine);

    await user.click(within(card()).getByRole("button", { name: "Launch" }));
    await waitFor(() => expect(engine.decisions).toHaveLength(1));
    expect(card()).toHaveTextContent("Launching…");
    await engineDoes(() =>
      engine.settleCampaign("card-1", "sent", "Sending: “Atlas: Germany” is active."),
    );
    await openSettled(card());

    expect(card()).not.toHaveTextContent(/Launching…|Done\./);
    expect(card()).toHaveTextContent("Sending: “Atlas: Germany” is active.");
    expect(engine.decisions).toMatchObject([
      { approval_id: "card-1", decision: "approve", by: "pressed" },
    ]);
  });

  it("a launch that failed keeps the failure reason on its card", async () => {
    const engine = new FakeEngine();
    const { user } = await proposed(engine);
    await user.click(within(card()).getByRole("button", { name: "Launch" }));
    const refused =
      "Instantly answered with an error (400): No sending accounts. Nothing was sent.";

    await engineDoes(() => engine.settleCampaign("card-1", "failed", null, refused));
    expect(card()).toHaveTextContent("No sending accounts");
  });

  it("Deny sends nothing and says nothing", async () => {
    const engine = new FakeEngine();
    const { user } = await proposed(engine);

    await user.click(within(card()).getByRole("button", { name: "Deny" }));

    await waitFor(() => expect(within(card()).queryByRole("button", { name: "Deny" })).toBeNull());
    expect(card()).not.toHaveTextContent("Dismissed.");
    expect(engine.decisions).toMatchObject([
      { approval_id: "card-1", decision: "dismiss", by: "pressed" },
    ]);
  });

  it("waits on the Approvals page, open there, and leaves it once its yes goes", async () => {
    const engine = new FakeEngine();
    engine.cards.set(LAUNCH.id, structuredClone(LAUNCH));
    const { user } = await openMainWindow({ engine });
    await railTo(user, /^Needs you/);

    await screen.findByRole("region", { name: LAUNCH.summary });
    expect(card()).toHaveTextContent(/^Instantly/);
    expect(card()).not.toHaveTextContent("Instantly · Campaign");
    expect(within(card()).getByRole("heading", { name: LAUNCH.summary })).toBeVisible();
    expect(card()).toHaveTextContent("120 people · from priya@acme-mail.com");
    await user.click(within(card()).getByRole("button", { name: "Launch" }));
    await act(async () => engine.settleCampaign("card-1", "failed", null, "Instantly said no."));

    await waitFor(() => expect(screen.queryByRole("region", { name: LAUNCH.summary })).toBeNull());
    expect(screen.queryByText(/Not sent/)).toBeNull();
  });
});

const START: AppLaunch = {
  app: "Hunter",
  action: "Start-Sequence",
  called: "sequence",
  campaign: "42",
  people: null,
  runs_on: [{ name: "id", value: "42" }],
  outcome: null,
};

const APP_LAUNCH: ApprovalCard = {
  ...LAUNCH,
  id: "card-2",
  kind: "app.launch",
  account: "rowan@example.com",
  summary: "Run Start-Sequence in Hunter",
  body: { kind: "app.launch", app_launch: START },
};

const ADD_THREE: ApprovalCard = {
  ...APP_LAUNCH,
  summary: "Run Add-Sequence-Recipients in Hunter for 3 people",
  body: {
    kind: "app.launch",
    app_launch: {
      ...START,
      action: "Add-Sequence-Recipients",
      people: 3,
      runs_on: [
        { name: "id", value: "42" },
        { name: "emails", value: '["anna@werk1.de", "ben@werk1.de"]' },
        { name: "lead_ids", value: "[9]" },
      ],
    },
  },
};

const appCard = (summary = APP_LAUNCH.summary) => screen.getByRole("region", { name: summary });

const ran: AppLaunchOutcome = {
  said: "Ran Start-Sequence in Hunter.",
  answer: '{"data": {"started": true}}',
};

describe("the launch card for an app", () => {
  it("shows the app, the action, the sequence and that everyone in it gets its emails, with no Edit", async () => {
    await proposed(new FakeEngine(), APP_LAUNCH);

    expect(appCard()).toHaveTextContent("Action Start sequence");
    expect(appCard()).toHaveTextContent("Sequence 42");
    expect(appCard()).toHaveTextContent("People everyone in the sequence");
    expect(appCard()).not.toHaveTextContent("press Launch");
    expect(appCard()).toHaveTextContent("id 42");
    for (const name of ["Launch", "Deny"])
      expect(within(appCard()).getByRole("button", { name })).toBeEnabled();
    expect(within(appCard()).queryByRole("button", { name: "Edit" })).toBeNull();
  });

  it("counts the people it adds", async () => {
    await proposed(new FakeEngine(), ADD_THREE);

    const shown = appCard(ADD_THREE.summary);
    expect(shown).toHaveTextContent("Action Add sequence recipients");
    expect(shown).toHaveTextContent("People 3 people");
    expect(shown).toHaveTextContent('emails ["anna@werk1.de", "ben@werk1.de"]');
  });

  it("once launched shows what the app answered, with a compact outcome", async () => {
    const engine = new FakeEngine();
    const { user } = await proposed(engine, APP_LAUNCH);

    await user.click(within(appCard()).getByRole("button", { name: "Launch" }));
    await waitFor(() => expect(engine.decisions).toHaveLength(1));
    await engineDoes(() => engine.settleAppLaunch("card-2", "sent", ran));
    await openSettled(appCard());

    expect(appCard()).not.toHaveTextContent(/Launching…|Done\./);
    expect(appCard()).toHaveTextContent(ran.said);
    expect(within(appCard()).getByLabelText("What came back")).toHaveTextContent('"started": true');
    expect(engine.decisions).toMatchObject([
      { approval_id: "card-2", decision: "approve", by: "pressed" },
    ]);
  });

  it("waits on the Approvals page and leaves it once its yes goes, however it went", async () => {
    const engine = new FakeEngine();
    engine.cards.set(APP_LAUNCH.id, structuredClone(APP_LAUNCH));
    const { user } = await openMainWindow({ engine });
    await railTo(user, /^Needs you/);

    await screen.findByRole("region", { name: APP_LAUNCH.summary });
    expect(appCard()).toHaveTextContent("Sequence 42");
    await user.click(within(appCard()).getByRole("button", { name: "Launch" }));
    const refused = "Hunter said: Connect an email account first. Nothing was sent.";
    await act(async () => engine.settleAppLaunch("card-2", "failed", null, refused));

    await waitFor(() =>
      expect(screen.queryByRole("region", { name: APP_LAUNCH.summary })).toBeNull(),
    );
    expect(screen.queryByText(/Not sent/)).toBeNull();
  });
});
