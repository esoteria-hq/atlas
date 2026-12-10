// The preview's cards waiting for the rep's yes: one of every kind the engine proposes (both ways a
// purchase is paid), newest first as Approvals shows them, and what each is worth where a deal backs
// it (one of them the rep's own figure, "You said"). Dana Whitfield sells for Northwind; the people
// are the Rolodex week's.
import type { ApprovalCard, Worth } from "../src/contract/generated";

const MAC = "Dana's MacBook Pro";
const minutesAgo = (minutes: number) => Date.now() / 1000 - minutes * 60;
const inDays = (days: number, hour: number, minutes = 0) => {
  const at = new Date();
  at.setDate(at.getDate() + days);
  at.setHours(hour, minutes, 0, 0);
  return at.toISOString();
};

/** What the waiting cards are worth, as the engine works it out from the Rolodex's deals. */
const WORTH: Record<string, Worth> = {
  "c-slack": {
    deal_id: "deal-acme-pilot",
    amount_cents: 1_200_000,
    currency: "USD",
    book: "grow",
    basis: "the Acme pilot",
    how: "Acme's open deal, $12,000 at Contract Sent, read from HubSpot deal 18273645 on 3 Oct",
    source: "HubSpot deal 18273645",
    by: "atlas",
  },
  "c-crm": {
    deal_id: "deal-acme-pilot",
    amount_cents: 1_200_000,
    currency: "USD",
    book: "grow",
    basis: "the Acme pilot",
    how: "Acme's open deal, $12,000 at Contract Sent, read from HubSpot deal 18273645 on 3 Oct",
    source: "HubSpot deal 18273645",
    by: "atlas",
  },
  // The rep said this one's worth more than the CRM has it ("it's worth 15k").
  "c-text": {
    deal_id: "deal-acme-pilot",
    amount_cents: 1_500_000,
    currency: "USD",
    book: "grow",
    basis: "the Acme pilot",
    how: "You said it's worth $15,000",
    source: "You said",
    by: "rep",
  },
  "c-microsoft": {
    deal_id: "deal-contoso-expansion",
    amount_cents: 1_400_000,
    currency: "USD",
    book: "save",
    basis: "Contoso's Q1 expansion",
    how: "Contoso's open expansion, $14,000 at Negotiation, read from HubSpot deal 18273990 on 2 Oct",
    source: "HubSpot deal 18273990",
    by: "atlas",
  },
};

/** The kinds the engine never sends on a spoken approve (its `CLICK_ONLY`; the preview's cards
 * reach no more than ten people, so none needs a click for its size). */
const CLICK_ONLY = new Set<ApprovalCard["kind"]>([
  "credits.spend",
  "instantly.send",
  "app.launch",
  "finance.write",
  "finance.buy",
  "tool.action",
  "google.request",
  "microsoft.request",
  "sales.quote",
  "rule.change",
  "screen_control.lease",
]);

/** What each kind's yes says, as the engine names it (atlas/api/yes_words.py): a new meeting
 * books, the preview's money-app change saves a memo, its tool's write makes a Linear issue. */
const YES: Record<ApprovalCard["kind"], string> = {
  "email.send": "Send",
  "calendar.change": "Update",
  "google.request": "Run",
  "microsoft.request": "Run",
  "slack.send": "Send",
  "notes.append": "Add to note",
  "imessage.send": "Send",
  "crm.change": "Update",
  "browser.send": "Send",
  "credits.spend": "Spend credits",
  "instantly.send": "Launch",
  "app.launch": "Launch",
  "finance.write": "Save memo",
  "finance.buy": "Buy",
  "tool.action": "Create issue",
  "sales.quote": "Pay and start",
  "rule.change": "Add rule",
  "auto_review.action": "Allow once",
  "mac_app.use": "Allow",
  "screen_control.lease": "Allow",
  "skill.save": "Save skill",
  "lessons.offer": "Send without asking",
};

/** A card with nothing on it but who, where and what; each kind fills in its own part. */
export function card(
  id: string,
  session: string,
  minutes: number,
  fields: Partial<ApprovalCard> & Pick<ApprovalCard, "kind" | "summary">,
): ApprovalCard {
  const status = fields.status ?? "pending";
  return {
    id,
    session_id: session,
    account: "dana@northwind.io",
    status,
    lifecycle: fields.lifecycle ?? { status },
    edited: false,
    body: { kind: "tool.action", tool_action: { app: "Atlas", lines: [] } },
    proposed_at: minutesAgo(minutes),
    click_only: CLICK_ONLY.has(fields.kind),
    yes_word:
      fields.body?.kind === "calendar.change" && fields.body.calendar.action === "create"
        ? "Book"
        : YES[fields.kind],
    value: WORTH[id] ?? null,
    place: "approvals",
    category: WORTH[id]?.book ?? "answer",
    category_reason: WORTH[id]?.basis ? `Reaches ${WORTH[id].basis}` : "",
    ...fields,
  };
}

const TICKET = {
  item: "SaaStr Annual 2027 ticket",
  merchant: "SaaStr",
  site: "https://www.saastrannual.com",
  amount: { amount_minor: 39900, currency: "USD", display: "$399.00" },
  lines: [{ label: "1 x SaaStr Annual 2027 ticket", value: "$399.00" }],
  test: false,
  outcome: null,
  confirmation: null,
};

/** Every card waiting, one of each kind, and the booking card a guest's pick of offered times
 * makes. */
export const WAITING: ApprovalCard[] = [
  card("c-email", "s-globex", 12, {
    kind: "email.send",
    summary: "Email to marcus@globex.com: Globex renewal: revised terms",
    body: {
      kind: "email.send",
      email: {
        to: ["marcus@globex.com"],
        cc: ["sam@northwind.io"],
        bcc: [],
        subject: "Re: Globex renewal: revised terms",
        body:
          "Hi Marcus,\n\nAs promised, the revised renewal terms: 120 seats at $187.50 a year, 10% " +
          "off the list price, with the same support plan.\n\nHappy to walk procurement through it " +
          "on our call today.\n\nBest,\nDana",
        thread_id: "t-globex-renewal",
        attached: [{ name: "Globex renewal terms.pdf", size: 184_000, source: "file" }],
      },
    },
  }),
  card("c-invite", "s-contoso", 40, {
    kind: "calendar.change",
    summary: "Invite elena@contoso.com: Contoso Q1 expansion",
    body: {
      kind: "calendar.change",
      calendar: {
        action: "create",
        title: "Contoso Q1 expansion",
        start: inDays(2, 11),
        end: inDays(2, 11, 30),
        attendees: ["elena@contoso.com"],
        location: "https://meet.google.com/qrs-tuvw-xyz",
        description: "Q1 numbers for 40 more seats, as Elena asked on Oct 2.",
        response: null,
      },
    },
  }),
  // Priya picked one of the times Dana offered from Find a time: the calendar.offers job's card.
  card("c-booking", "s-offer-acme", 50, {
    kind: "calendar.change",
    summary: "Invite priya@acme.com: Acme security review, at the time priya@acme.com picked",
    body: {
      kind: "calendar.change",
      calendar: {
        action: "create",
        title: "Acme security review",
        start: inDays(3, 14),
        end: inDays(3, 14, 30),
        attendees: ["priya@acme.com"],
        location: "",
        description: "",
        response: null,
        conference: true,
      },
    },
  }),
  card("c-nudge", "s-fabrikam", 65, {
    kind: "email.send",
    summary: "Email to nina@fabrikam.com: Fabrikam pilot: next step",
    body: {
      kind: "email.send",
      email: {
        to: ["nina@fabrikam.com"],
        cc: [],
        bcc: [],
        subject: "Fabrikam pilot: next step",
        body:
          "Hi Nina,\n\nThe pilot wraps on Friday. Shall I send the order form for the 24 seats so " +
          "there's no gap after it ends?\n\nBest,\nDana",
        thread_id: "t-fabrikam-pilot",
      },
    },
  }),
  card("c-slack", "s-pipeline", 90, {
    kind: "slack.send",
    summary: "Slack to #deals: Acme pilot update",
    body: {
      kind: "slack.send",
      slack: {
        workspace: "Northwind",
        workspace_address: "northwind.slack.com",
        destination: {
          channel_id: "C0DEALS",
          label: "#deals",
          kind: "channel",
          shared: false,
          members: 14,
        },
        thread: null,
        text: "Acme pilot: kickoff held, security review Thursday, $12k in Contract Sent. @Sam Okafor",
        markup:
          "Acme pilot: kickoff held, security review Thursday, $12k in Contract Sent. <@U0SAM>",
        warnings: [],
      },
    },
  }),
  card("c-crm", "s-acme", 110, {
    kind: "crm.change",
    summary: "Change Acme pilot in HubSpot: stage to Contract sent, close date to Nov 30",
    body: {
      kind: "crm.change",
      crm: {
        crm: "HubSpot",
        kind: "deal",
        record: "deal 18273645",
        name: "Acme pilot",
        changes: [
          { field: "stage", label: "Stage", old: "Presentation scheduled", new: "Contract sent" },
          { field: "close_date", label: "Close date", old: "", new: "2026-11-30" },
        ],
        note: "Priya signs Thursday, after the security review.",
        stages: [
          "Appointment scheduled",
          "Qualified to buy",
          "Presentation scheduled",
          "Decision maker bought-in",
          "Contract sent",
          "Closed won",
          "Closed lost",
        ],
      },
    },
  }),
  card("c-note", "s-acme", 125, {
    kind: "notes.append",
    account: MAC,
    summary: "Add to “Acme call” in Notes",
    body: {
      kind: "notes.append",
      note: {
        mac: MAC,
        title: "Acme call",
        folder: "Deals",
        account: "iCloud",
        shared: true,
        text: "Next: send the security questionnaire answers by Wednesday.",
      },
    },
  }),
  card("c-text", "s-acme", 140, {
    kind: "imessage.send",
    account: MAC,
    summary: "Text to Acme deal",
    body: {
      kind: "imessage.send",
      text_message: {
        mac: MAC,
        to: "Acme deal",
        group: true,
        people: ["+15551234567", "priya@acme.com"],
        replying_to: { sender: "priya@acme.com", text: "Can someone send the order form?" },
        text: "Sending it now, Priya.",
        attached: [{ name: "Acme order form.pdf", size: 182 * 1024, source: "published" }],
      },
    },
  }),
  card("c-google", "s-acme", 160, {
    kind: "google.request",
    summary: "Add a task: Call Priya about the security review",
    body: {
      kind: "google.request",
      request: {
        app: "Google",
        method_id: "tasks.tasks.insert",
        http_method: "POST",
        url: "https://tasks.googleapis.com/tasks/v1/lists/@default/tasks",
        body: '{\n  "title": "Call Priya about the security review",\n  "due": "2026-10-15"\n}',
      },
    },
  }),
  card("c-microsoft", "s-contoso", 175, {
    kind: "microsoft.request",
    account: "dana@northwind.onmicrosoft.com",
    summary: "Share “Contoso Q1 numbers.xlsx” with elena@contoso.com",
    body: {
      kind: "microsoft.request",
      request: {
        app: "Microsoft",
        method_id: "drive.items.invite",
        http_method: "POST",
        url: "https://graph.microsoft.com/v1.0/me/drive/items/01ABC/invite",
        body:
          '{\n  "recipients": [{ "email": "elena@contoso.com" }],\n  "roles": ["read"],\n' +
          '  "requireSignIn": true\n}',
      },
    },
  }),
  card("c-credits", "s-prospects", 190, {
    kind: "credits.spend",
    summary: "Get emails from Apollo for “Sustainability heads”",
    body: {
      kind: "credits.spend",
      spend: {
        app: "Apollo",
        action: "Get work emails",
        prospect_list: "Sustainability heads",
        count: 40,
        most: 64,
        unit: "people",
        credits_each: 1,
        estimated_credits: 40,
        balance: 1250,
        left_out: 2,
        warnings: [],
        outcome: null,
      },
    },
  }),
  card("c-app-action", "s-prospects", 200, {
    kind: "credits.spend",
    summary: "Run Email-Finder in Hunter",
    body: {
      kind: "credits.app_action",
      app_action: {
        app: "Hunter",
        action: "Email-Finder",
        runs_on: [
          { name: "domain", value: "fourthcoffee.com" },
          { name: "full_name", value: "Anna Weber" },
        ],
        estimated_credits: 1,
        up_to: true,
        balance: 2380,
        warnings: [],
        outcome: null,
      },
    },
  }),
  card("c-campaign", "s-prospects", 215, {
    kind: "instantly.send",
    account: "Northwind Outbound",
    summary: "Launch “Atlas: Sustainability heads” in Northwind Outbound",
    body: {
      kind: "instantly.send",
      campaign: {
        action: "launch",
        workspace: "Northwind Outbound",
        campaign: "Atlas: Sustainability heads",
        status: "draft",
        people: 38,
        adding: [],
        left_out: [],
        emails: [
          {
            variants: [
              {
                subject: "Carbon reporting before the audit",
                text: "Hi {{firstName}},\nA quick question about how {{companyName}} reports Scope 3.",
              },
            ],
            then_wait_days: 3,
          },
          { variants: [{ subject: "", text: "Following up on my note." }], then_wait_days: 0 },
        ],
        cc: [],
        bcc: [],
        sending_accounts: ["dana@northwind-mail.com"],
        schedule: ["Mon,Tue,Wed,Thu,Fri 09:00-17:00 America/New_York"],
        daily_limit: 40,
        stop_on_reply: true,
        outcome: null,
      },
    },
  }),
  card("c-app-launch", "s-prospects", 230, {
    kind: "app.launch",
    summary: "Run Start-Sequence in Hunter",
    body: {
      kind: "app.launch",
      app_launch: {
        app: "Hunter",
        action: "Start-Sequence",
        called: "sequence",
        campaign: "42",
        people: null,
        runs_on: [{ name: "id", value: "42" }],
        outcome: null,
      },
    },
  }),
  card("c-browser", "s-wingtip", 250, {
    kind: "browser.send",
    account: "www.linkedin.com",
    summary: "LinkedIn message to Rosa Lima",
    body: {
      kind: "browser.send",
      browser: {
        url: "https://www.linkedin.com/sales/inbox/compose",
        site: "LinkedIn",
        title: "Message Rosa Lima",
        button: "Send",
        fields: [
          { label: "Subject", value: "Wingtip's reporting season" },
          {
            label: "Message",
            value: "Hi Rosa,\nYou mentioned Wingtip is rebuilding its reporting. Worth a call?",
          },
        ],
      },
    },
  }),
  card("c-finance", "s-expenses", 270, {
    kind: "finance.write",
    summary: "Set the memo on NOBU MALIBU, $184.50 on Oct 11",
    body: {
      kind: "finance.write",
      finance: {
        app: "Brex",
        action: "memo_set",
        lines: [
          { label: "Merchant", value: "NOBU MALIBU" },
          { label: "Amount", value: "$184.50" },
          { label: "Date", value: "2026-10-11" },
          { label: "Memo now", value: "None" },
          { label: "New memo", value: "Dinner with Acme (Priya Shah)" },
        ],
        money: { amount_minor: 18450, currency: "USD", display: "$184.50" },
        warnings: [],
        outcome: null,
      },
    },
  }),
  card("c-buy-link", "s-expenses", 290, {
    kind: "finance.buy",
    summary: "Buy SaaStr Annual 2027 ticket from SaaStr for $399.00 with Visa ending 4242",
    body: {
      kind: "finance.buy",
      purchase: {
        ...TICKET,
        provider: "link",
        app: "Link",
        card: "Visa ending 4242",
        pay_with: ["Visa ending 4242"],
        status: "Waiting for you in Link",
      },
    },
  }),
  card("c-buy-ramp", "s-expenses", 300, {
    kind: "finance.buy",
    summary: "Buy SaaStr Annual 2027 ticket from SaaStr for $399.00 with your Ramp Agent Card",
    body: {
      kind: "finance.buy",
      purchase: {
        ...TICKET,
        provider: "ramp",
        app: "Ramp",
        card: "Ramp Agent Card (Events)",
        pay_with: ["Ramp Agent Card (Events)", "Visa ending 4242"],
        status: null,
      },
    },
  }),
  card("c-quote", "s-prospects", 210, {
    kind: "sales.quote",
    account: "Atlas",
    summary: "Find work emails, up to 64",
    body: {
      kind: "sales.quote",
      quote: {
        who: "The Sustainability heads list",
        lines: [
          {
            step: "work_emails",
            what: "Find work emails",
            most: 64,
            per: null,
            price_each_micro_usd: 1_000,
            most_cost_micro_usd: 64_000,
          },
        ],
        sending: null,
        footer: null,
        mailboxes: null,
        renewing: null,
        mailboxes_ready: null,
        maximum_micro_usd: 64_000,
        set_aside_micro_usd: 70_000,
        balance_micro_usd: 1_000_000_000,
        left_after_micro_usd: 999_930_000,
        held_back: null,
        expires_at: Date.now() / 1000 + 24 * 3600,
        receipt: null,
      },
    },
  }),
  card("c-rule", "s-pipeline", 330, {
    kind: "rule.change",
    account: "Atlas",
    summary: 'Add rule to Allow automatically: "Send my follow-up emails without asking"',
    heading: "Add rule?",
    body: {
      kind: "rule.change",
      rule: {
        action: "add",
        text: "Send my follow-up emails without asking",
        kind: "allow_automatically",
        before: null,
      },
    },
  }),
  card("c-skill", "s-pipeline", 328, {
    kind: "skill.save",
    account: "Atlas",
    summary: "Save as a skill: renewal-account-summary",
    heading: "Save as a skill?",
    body: {
      kind: "skill.save",
      skill: {
        action: "save",
        name: "renewal-account-summary",
        description: "Use this before a renewal call, for a one-page summary of the account.",
        body: "# Steps\n1. Pull the account's open deals, owner and last touch from the CRM.\n2. Add the renewal date and what changed since the last call.\n3. Keep it to one page.",
        why: "You asked for a one-page account summary before three renewal calls this week: Monday, Wednesday and Friday.",
      },
    },
  }),
  card("c-offer", "s-pipeline", 327, {
    kind: "lessons.offer",
    account: "Atlas",
    summary:
      "Send these without asking? Send emails from me@example.com to dana@globex.com without a draft card",
    heading:
      "You sent my last 8 emails to Dana Lee as I wrote them. Send emails to Dana Lee without asking me?",
    body: {
      kind: "lessons.offer",
      offer: {
        offer: "send_without_asking",
        said: "You sent my last 8 emails to Dana Lee as I wrote them. Send emails to Dana Lee without asking me?",
        changes: "allow_automatically",
        change: "Send emails from me@example.com to dana@globex.com without a draft card",
      },
    },
  }),
  card("c-auto-review", "s-pipeline", 325, {
    kind: "auto_review.action",
    account: "dana@northwind.io",
    summary: "Change Acme pilot in HubSpot: stage to Closed lost",
    heading: "Mark the Acme pilot lost",
    body: {
      kind: "auto_review.action",
      auto_review: {
        reason:
          "This marks the Acme pilot as lost in HubSpot. Nobody asked for that change in this chat.",
        rule: "Update deal stages in HubSpot when the user asks",
        review_failed: false,
        why_failed: null,
        app: "CRM",
        lines: [
          { label: "Record", value: "companies/acme.md#Acme pilot" },
          { label: "Changes", value: '{"stage": "Closed lost"}' },
        ],
      },
    },
  }),
  card("c-mac-app", "s-pipeline", 322, {
    kind: "mac_app.use",
    account: "Your Mac",
    summary: "Atlas can see Numbers and click and type in it",
    heading: "Let Atlas use Numbers on your Mac?",
    no_word: "Don't allow",
    always_allow: true,
    body: { kind: "mac_app.use", mac_app: { app: "Numbers" } },
  }),
  card("c-screen-control", "s-pipeline", 321, {
    kind: "screen_control.lease",
    account: MAC,
    summary:
      "Atlas will control your cursor and keyboard on this computer for this task. Press Cmd+Shift+Escape or move the mouse to stop immediately.",
    heading: "Let Atlas control your screen for this task?",
    no_word: "Don't allow",
    always_allow: false,
    body: {
      kind: "screen_control.lease",
      screen_control: { shortcut: "Cmd+Shift+Escape", device_name: MAC },
    },
  }),
  card("c-tool", "s-pipeline", 320, {
    kind: "tool.action",
    account: "Northwind Linear",
    summary: "Make a Linear issue: Acme needs SSO before signing",
    heading: "Create the Linear issue Acme needs SSO before signing",
    body: {
      kind: "tool.action",
      tool_action: {
        app: "Linear",
        lines: [
          { label: "Title", value: "Acme needs SSO before signing" },
          { label: "Team", value: "SALES-OPS" },
          { label: "Priority", value: "2" },
        ],
      },
    },
  }),
];
