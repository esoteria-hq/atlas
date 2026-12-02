// Nothing a yes changes or sends is folded (FIX-SPEC-R5 R38, bar 4.8): a finance change shows
// every line; an invite keeps a rename, when, who, who is taken off, a place that moves and the
// note's first line in sight; a Slack message keeps where it lands; and a field this revision
// changed is in sight and marked, whatever the face folds.
import { render, screen, within } from "@testing-library/react";
import type { ReactElement } from "react";
import { describe, expect, it } from "vitest";
import type { ApprovalCard, CalendarChange, SlackMessage } from "../../src/contract/generated";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { CONNECTORS_KEY, type Connector } from "../../src/renderer/api/connectors";
import { type AtlasSources, SourcesContext } from "../../src/renderer/api/sources";
import { CalendarShown } from "../../src/renderer/app/approvals/CalendarCard";
import { FinanceShown, PurchaseShown } from "../../src/renderer/app/approvals/FinanceCard";
import { AppActionShown, CostEditor } from "../../src/renderer/app/approvals/CostCard";
import { SlackShown } from "../../src/renderer/app/approvals/SlackCard";

/** The connectors the window has read; undefined while they have not loaded. */
const connectors: { now: Connector[] | undefined } = { now: undefined };

/** What is in sight: a field drawn and not inside a closed Details. */
const inSight = (label: string) => {
  const field = document.querySelector(`[data-field="${label}"]`);
  return !!field && !field.closest("[hidden]");
};
const folded = (label: string) => {
  const field = document.querySelector(`[data-field="${label}"]`);
  return !!field && !!field.closest("[hidden]");
};

/** Every read answers nothing: these faces draw from the card alone. */
const NO_READS = new Proxy({}, { get: () => async () => null }) as AtlasSources;
const draw = (face: ReactElement) => {
  const client = new QueryClient();
  if (connectors.now) client.setQueryData(CONNECTORS_KEY, { connectors: connectors.now });
  return render(
    <QueryClientProvider client={client}>
      <SourcesContext value={NO_READS}>{face}</SourcesContext>
    </QueryClientProvider>,
  );
};

describe("a finance change", () => {
  it("renders every line that says something and no Details", () => {
    draw(
      <FinanceShown
        heading="Set the memo on NOBU MALIBU, $184.50 on Oct 11"
        done={false}
        change={{
          app: "Brex",
          action: "memo_set",
          lines: [
            { label: "Merchant", value: "NOBU MALIBU" },
            { label: "Memo now", value: "Team lunch" },
            { label: "New memo", value: "Dinner with Acme (Priya Shah)" },
          ],
          money: { amount_minor: 18450, currency: "USD", display: "$184.50" },
          warnings: [],
          outcome: null,
        }}
      />,
    );
    expect(inSight("Memo now")).toBe(true);
    expect(inSight("New memo")).toBe(true);
    expect(screen.getByText("Dinner with Acme (Priya Shah)")).toBeVisible();
    expect(screen.queryByRole("button", { name: "Details" })).toBeNull();
  });
});

const INVITE: CalendarChange = {
  action: "update",
  title: "Contoso expansion",
  start: "2026-11-12T15:00:00Z",
  end: "2026-11-12T15:30:00Z",
  attendees: ["elena@contoso.com"],
  location: "Room 4",
  description: "Walk through the expansion terms.",
  response: null,
  conference: true,
  zone: "America/New_York",
  before: {
    title: "Contoso expansion",
    start: "2026-11-12T15:00:00Z",
    end: "2026-11-12T15:30:00Z",
    location: "Room 4",
  },
} as CalendarChange;

describe("an invite", () => {
  it("keeps When, Guests and the note's one line in sight; the call and an unchanged place fold", () => {
    draw(<CalendarShown change={INVITE} />);
    expect(inSight("When")).toBe(true);
    expect(inSight("Guests")).toBe(true);
    expect(inSight("Notes")).toBe(true);
    expect(folded("Call")).toBe(true);
    expect(folded("Where")).toBe(true);
    // A note that fits one line is drawn once.
    expect(screen.getAllByText("Walk through the expansion terms.")).toHaveLength(1);
  });

  it("shows a guest taken off in sight", () => {
    draw(<CalendarShown change={{ ...INVITE, removed: ["sam@contoso.com"] }} />);
    expect(inSight("Taken off")).toBe(true);
  });

  it("shows a rename in sight", () => {
    draw(
      <CalendarShown
        change={{
          ...INVITE,
          title: "Contoso terms",
          before: { ...(INVITE.before as NonNullable<CalendarChange["before"]>) },
        }}
      />,
    );
    expect(inSight("Renamed to")).toBe(true);
  });

  it("shows a moved place in sight, with the old one", () => {
    draw(<CalendarShown change={{ ...INVITE, location: "Room 9" }} />);
    expect(inSight("Where")).toBe(true);
    expect(document.querySelector('[data-field="Where"]')).toHaveTextContent("Room 9 (was Room 4)");
  });

  it("keeps a field this revision changed in sight and marked, though the face folds it", () => {
    // A new meeting (no `before`) whose place this revision changed: Where folds at rest.
    draw(<CalendarShown change={{ ...INVITE, before: null }} changed={["location"]} />);
    expect(inSight("Where")).toBe(true);
    expect(document.querySelector('[data-field="Where"] mark')).not.toBeNull();
  });

  it("draws a long note as one line in sight, its whole in the title, and whole under Details", () => {
    const long =
      "Walk through the expansion terms, the 40 seats, the security review Priya asked for and the date the pilot converts.";
    draw(<CalendarShown change={{ ...INVITE, description: long }} />);
    // R198: the line in sight is cut and ends in an ellipsis; its whole is its title and name.
    const shownLine = document.querySelector(`[title="${long}"]`) as HTMLElement;
    expect(shownLine.closest("[hidden]")).toBeNull();
    expect(shownLine).toHaveClass("line-clamp-1");
    expect(shownLine.textContent?.endsWith("…")).toBe(true);
    expect(shownLine).toHaveAccessibleName(long);
    const whole = screen.getAllByText(long);
    expect(whole.find((note) => note.closest("[hidden]"))).toBeDefined();
  });
});

const MESSAGE: SlackMessage = {
  workspace: "Northwind",
  workspace_address: "northwind.slack.com",
  destination: { channel_id: "C0", label: "#deals", kind: "channel", shared: false, members: 6 },
  thread: { thread_ts: "1.1", author: "Priya Rao", preview: "Where are the terms?" },
  text: "Terms sent.",
  markup: "Terms sent.",
  warnings: [],
} as SlackMessage;

const SLACK = {
  id: "card-slack",
  kind: "slack.send",
  account: "dana@northwind.io",
  heading: "Reply in #deals",
  slack: MESSAGE,
} as ApprovalCard;

const slack = (id: string, status: Connector["status"]): Connector =>
  ({ id, connector: "slack", name: "Slack", status, account: `${id}@x in W` }) as Connector;

const drawSlack = () =>
  draw(<SlackShown card={SLACK} slack={MESSAGE} off={{ takenOff: [], takeOff: null }} />);

describe("a Slack message", () => {
  it("keeps the message it answers in sight; one workspace folds", () => {
    connectors.now = [slack("a", "on")];
    drawSlack();
    expect(inSight("Replying to")).toBe(true);
    expect(within(document.body).getByText(/Where are the terms\?/)).toBeVisible();
    expect(folded("Workspace")).toBe(true);
  });

  it("shows the workspace once two Slack connections are on", () => {
    connectors.now = [slack("a", "on"), slack("b", "on")];
    drawSlack();
    expect(inSight("Workspace")).toBe(true);
  });

  it("folds the workspace while the connectors have not loaded", () => {
    connectors.now = undefined;
    drawSlack();
    expect(folded("Workspace")).toBe(true);
  });
});

// R198 (F5): a fold may hide detail, never what the yes pays for, books or sends. With Details
// closed, every "in sight" label is drawn and every "may fold" label is not.
describe("what a spend or booking card may fold (R198)", () => {
  const SPEND = {
    app: "Apollo",
    action: "Get work emails",
    prospect_list: "Sustainability heads",
    count: 200,
    most: 200,
    unit: "people" as const,
    credits_each: 1,
    estimated_credits: 200,
    balance: 1250 as number | null,
    left_out: 0,
    warnings: [],
    outcome: null,
  };
  const editor = (spend: typeof SPEND) =>
    draw(
      <CostEditor
        spend={spend}
        disabled={false}
        yes="Spend"
        onYes={() => {}}
        onCancel={() => {}}
      />,
    );

  it("a spend keeps action, list, how many and the estimate in sight; a covered balance folds", () => {
    editor(SPEND);
    for (const label of ["Action", "List", "How many", "Estimate"])
      expect(inSight(label)).toBe(true);
    expect(folded("Balance")).toBe(true);
  });

  it("a spend over its balance, or with none, keeps the balance in sight", () => {
    editor({ ...SPEND, balance: 150 });
    expect(inSight("Balance")).toBe(true);
    document.body.innerHTML = "";
    editor({ ...SPEND, balance: null });
    expect(inSight("Balance")).toBe(true);
  });

  it("an app action keeps action and estimate in sight; a covered balance folds, an unknown one doesn't", () => {
    const action = {
      app: "Clay",
      action: "enrich_company",
      runs_on: [],
      estimated_credits: 20,
      up_to: false,
      balance: 900 as number | null,
      warnings: [],
      outcome: null,
    } as unknown as Parameters<typeof AppActionShown>[0]["action"];
    draw(<AppActionShown action={action} done={false} />);
    expect(inSight("Action")).toBe(true);
    expect(inSight("Estimate")).toBe(true);
    expect(folded("Balance")).toBe(true);
    document.body.innerHTML = "";
    draw(<AppActionShown action={{ ...action, balance: null }} done={false} />);
    expect(inSight("Balance")).toBe(true);
  });

  it("a purchase of six items shows its card, four items and 'and 2 more'; five show all", () => {
    const purchase = (n: number) =>
      ({
        provider: "link",
        app: "Link",
        item: "Office supplies",
        merchant: "Staples",
        site: "staples.com",
        amount: { amount_minor: 6000, currency: "USD", display: "$60.00" },
        lines: Array.from({ length: n }, (_, i) => ({ label: `Item ${i + 1}`, value: "$10.00" })),
        card: "Visa ending 4242",
        pay_with: ["Visa ending 4242"],
        status: "Waiting for your yes.",
        test: false,
        outcome: null,
        confirmation: null,
      }) as Parameters<typeof PurchaseShown>[0]["purchase"];
    draw(<PurchaseShown cardId="c6" purchase={purchase(6)} paid={false} />);
    expect(inSight("Card")).toBe(true);
    for (const n of [1, 2, 3, 4]) expect(inSight(`Item ${n}`)).toBe(true);
    for (const n of [5, 6]) expect(inSight(`Item ${n}`)).toBe(false);
    expect(screen.getByText("and 2 more")).toBeInTheDocument();
    document.body.innerHTML = "";
    draw(<PurchaseShown cardId="c5" purchase={purchase(5)} paid={false} />);
    for (const n of [1, 2, 3, 4, 5]) expect(inSight(`Item ${n}`)).toBe(true);
    expect(screen.queryByText(/^and \d+ more$/)).toBeNull();
  });

  it("a new invite keeps its place in sight; a moved meeting that keeps its place folds it", () => {
    const { before: _before, ...fresh } = INVITE;
    void _before;
    draw(<CalendarShown change={{ ...fresh, action: "create" }} />);
    expect(inSight("Where")).toBe(true);
    document.body.innerHTML = "";
    draw(
      <CalendarShown
        change={{
          ...INVITE,
          before: {
            ...(INVITE.before as NonNullable<CalendarChange["before"]>),
            location: INVITE.location,
          },
        }}
      />,
    );
    expect(folded("Where")).toBe(true);
  });

  it("a note cut to its first line ends in an ellipsis character", () => {
    draw(
      <CalendarShown
        change={{ ...INVITE, description: "Walk through the terms.\nThen the pricing appendix." }}
      />,
    );
    const note = document.querySelector('[data-field="Notes"]');
    expect(note?.textContent?.endsWith("…")).toBe(true);
    expect(note?.textContent).toContain("Walk through the terms.");
  });
});
