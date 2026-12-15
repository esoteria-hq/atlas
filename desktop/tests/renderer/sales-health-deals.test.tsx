// Part 2 Sales UI: DealLine hygiene & stage tier, CampaignTile reply rate pill, and
// SalesHealthShelf deliverability gauge + 7-day rolling reply trajectory.
import { screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { SalesCampaignsHealth, SalesDealHygiene } from "../../src/contract/generated";
import type { DealRow } from "../../src/renderer/app/work/board/board-data";
import { CampaignTile } from "../../src/renderer/app/work/board/CampaignTile";
import { DealLine } from "../../src/renderer/app/work/board/DealsTable";
import { SalesHealthShelf } from "../../src/renderer/app/work/board/SalesHealthShelf";
import { campaign, draw, NOW, openDeal, page } from "./board-fixtures";

function dealRow(extra: Partial<DealRow> = {}): DealRow {
  const deal = openDeal(52_000, {
    name: "Rollout",
    stage: "negotiating",
    close: "2026-12-20",
    last_touch: "2026-11-10",
  });
  const entry = page("people/ben-ode.md", {
    company: "companies/fieldline.md",
    company_name: "Fieldline",
    last_touch: "2026-11-10",
    open_deal: deal,
  });
  return {
    key: "companies/fieldline.md:Rollout",
    deal,
    entry,
    quiet: null,
    ...extra,
  };
}

const WEEK_DAYS = [
  { day_iso: "2026-11-07", label: "Mon", sent: 10, replied: 1, reply_rate_pct: 10 },
  { day_iso: "2026-11-08", label: "Tue", sent: 12, replied: 2, reply_rate_pct: 13.6 },
  { day_iso: "2026-11-09", label: "Wed", sent: 15, replied: 3, reply_rate_pct: 16.2 },
  { day_iso: "2026-11-10", label: "Thu", sent: 14, replied: 4, reply_rate_pct: 19.6 },
  { day_iso: "2026-11-11", label: "Fri", sent: 10, replied: 3, reply_rate_pct: 21.3 },
  { day_iso: "2026-11-12", label: "Sat", sent: 4, replied: 2, reply_rate_pct: 23.1 },
  { day_iso: "2026-11-13", label: "Sun", sent: 0, replied: 3, reply_rate_pct: 27.7 },
];

function populatedHealth(extra: Partial<SalesCampaignsHealth> = {}): SalesCampaignsHealth {
  return {
    campaigns: [],
    trajectory: [
      { campaign_id: "camp-1", name: "Q4 Founders", days: WEEK_DAYS },
      {
        campaign_id: "camp-2",
        name: "RevOps Leaders",
        days: WEEK_DAYS.map((d, i) => ({ ...d, reply_rate_pct: 5 + i * 2 })),
      },
    ],
    deliverability: {
      domain: "acme.example",
      health_score_pct: 98.5,
      total_sent: 200,
      total_bounced: 3,
      bounce_rate_pct: 1.5,
      blocked_bounces: 4,
      spf: "pass",
      dkim: "missing",
      dmarc: "not_checked",
      inboxes: [
        {
          connection_id: "conn-1",
          provider: "gmail",
          label: "Gmail",
          account: "jordan@acme.example",
        },
        {
          connection_id: "conn-2",
          provider: "outlook",
          label: "Outlook",
          account: "sales@acme.example",
        },
      ],
    },
    ...extra,
  };
}

describe("DealLine hygiene and stage tier", () => {
  it("stays backward-compatible when hygiene is omitted", () => {
    const { container } = draw(
      <ul>
        <DealLine row={dealRow()} now={NOW} zone={undefined} onOpen={() => {}} />
      </ul>,
    );
    expect(container.querySelector("[data-stage-tier]")).toBeNull();
    expect(container.querySelector("[data-deal-hygiene]")).toBeNull();
    expect(container.innerHTML).not.toMatch(/text-grow|bg-grow|text-save|bg-save/);
    const button = screen.getByRole("button", { name: "Fieldline, Ben Ode" });
    expect(button).toHaveTextContent("Negotiating");
  });

  it("renders a 4-dash micro stage bar colored by stage tier when healthy", () => {
    const tier3: SalesDealHygiene = {
      deal_key: "companies/fieldline.md:Rollout",
      stage_tier: 3,
      flags: [],
    };
    const { container, redraw } = draw(
      <ul>
        <DealLine row={dealRow()} now={NOW} zone={undefined} onOpen={() => {}} hygiene={tier3} />
      </ul>,
    );
    const bar = container.querySelector<HTMLElement>("[data-stage-tier='3']");
    expect(bar).not.toBeNull();
    const dashes = [...(bar?.querySelectorAll<HTMLElement>("[data-stage-dash]") ?? [])];
    expect(dashes).toHaveLength(4);
    expect(dashes.map((d) => d.getAttribute("data-stage-dash"))).toEqual([
      "filled",
      "filled",
      "filled",
      "empty",
    ]);
    expect(dashes[0]?.className).toContain("bg-grow");
    expect(dashes[3]?.className).toContain("bg-paper-3");

    const tier1: SalesDealHygiene = {
      deal_key: "companies/fieldline.md:Rollout",
      stage_tier: 1,
      flags: [],
    };
    redraw(
      <ul>
        <DealLine row={dealRow()} now={NOW} zone={undefined} onOpen={() => {}} hygiene={tier1} />
      </ul>,
    );
    const tier1Dashes = [
      ...container.querySelectorAll<HTMLElement>("[data-stage-tier='1'] [data-stage-dash]"),
    ];
    expect(tier1Dashes[0]?.className).toContain("bg-ink-3");
    expect(tier1Dashes[1]?.className).toContain("bg-paper-3");
  });

  it("renders Past due, No next step, and No amount without duplicating Gone quiet", () => {
    const hygiene: SalesDealHygiene = {
      deal_key: "companies/fieldline.md:Rollout",
      stage_tier: 2,
      flags: ["gone_quiet", "past_due", "no_next_step", "no_amount"],
      days_quiet: 24,
      past_due_days: 5,
    };
    const { container } = draw(
      <ul>
        <DealLine
          row={dealRow({ quiet: 24 })}
          now={NOW}
          zone={undefined}
          onOpen={() => {}}
          hygiene={hygiene}
        />
      </ul>,
    );
    const button = screen.getByRole("button", { name: "Fieldline, Ben Ode" });
    expect(button.textContent?.match(/Gone quiet/g)).toHaveLength(1);
    expect(container.querySelector("[data-deal-quiet]")).toHaveTextContent("Gone quiet");

    const pastDue = container.querySelector<HTMLElement>("[data-deal-hygiene='past_due']");
    expect(pastDue).toHaveTextContent("Past due");
    expect(pastDue?.className).toContain("bg-warn-soft");
    expect(pastDue?.className).toContain("text-warn");

    expect(container.querySelector("[data-deal-hygiene='no_next_step']")).toHaveTextContent(
      "No next step",
    );
    expect(container.querySelector("[data-deal-hygiene='no_amount']")).toHaveTextContent(
      "No amount",
    );

    const filled = [
      ...container.querySelectorAll<HTMLElement>(
        "[data-stage-tier='2'] [data-stage-dash='filled']",
      ),
    ];
    expect(filled).toHaveLength(2);
    expect(filled[0]?.className).toContain("bg-save");
  });
});

describe("CampaignTile reply rate pill", () => {
  it("renders reply rate pill when sent > 0", () => {
    const { container } = draw(
      <CampaignTile
        campaign={campaign("r", { progress: { people: 100, sent: 65, replied: 18 } })}
        now={NOW}
        onOpen={() => {}}
      />,
    );
    const pill = container.querySelector<HTMLElement>("[data-campaign-reply-rate]");
    expect(pill).not.toBeNull();
    expect(pill).toHaveTextContent("27.7% reply");
    expect(pill?.className).toContain("tabular-nums");
  });

  it("omits reply rate pill when sent === 0", () => {
    const { container } = draw(
      <CampaignTile
        campaign={campaign("z", { progress: { people: 50, sent: 0, replied: 0 } })}
        now={NOW}
        onOpen={() => {}}
      />,
    );
    expect(container.querySelector("[data-campaign-reply-rate]")).toBeNull();
  });
});

describe("SalesHealthShelf", () => {
  it("returns null when health is null or completely empty", () => {
    const { container, redraw } = draw(<SalesHealthShelf health={null} />);
    expect(container.querySelector("[data-sales-health]")).toBeNull();

    redraw(
      <SalesHealthShelf
        health={{
          campaigns: [],
          trajectory: [],
          deliverability: {
            domain: null,
            health_score_pct: null,
            total_sent: 0,
            total_bounced: 0,
            bounce_rate_pct: null,
            blocked_bounces: 0,
            spf: "not_checked",
            dkim: "not_checked",
            dmarc: "not_checked",
            inboxes: [],
          },
        }}
      />,
    );
    expect(container.querySelector("[data-sales-health]")).toBeNull();
  });

  it("renders radial deliverability gauge, DNS states, bounce rate, and 7-day SVG trajectory", () => {
    const { container } = draw(<SalesHealthShelf health={populatedHealth()} />);
    expect(container.querySelector("[data-sales-health]")).not.toBeNull();

    const deliv = container.querySelector<HTMLElement>("[data-sales-deliverability]");
    expect(deliv).not.toBeNull();
    expect(deliv).toHaveTextContent("acme.example");
    expect(container.querySelector("[data-deliverability-score]")).toHaveTextContent("98.5%");
    expect(deliv).toHaveTextContent("Healthy");
    expect(container.querySelector("[data-deliverability-arc]")).not.toBeNull();
    expect(container.querySelector("[data-deliverability-inboxes='2']")).toHaveTextContent(
      "2 active inboxes",
    );
    expect(container.querySelector("[data-deliverability-bounce-rate]")).toHaveTextContent("1.5%");
    expect(container.querySelector("[data-deliverability-blocked-bounces]")).toHaveTextContent("4");

    expect(
      container.querySelector("[data-dns-record='spf'][data-dns-state='pass']"),
    ).toHaveTextContent("SPF · Pass");
    expect(
      container.querySelector("[data-dns-record='dkim'][data-dns-state='missing']"),
    ).toHaveTextContent("DKIM · Missing");
    expect(
      container.querySelector("[data-dns-record='dmarc'][data-dns-state='not_checked']"),
    ).toHaveTextContent("DMARC · Not checked");

    const traj = container.querySelector<HTMLElement>("[data-sales-trajectory]");
    expect(traj).not.toBeNull();
    expect(traj?.querySelectorAll("svg [data-trajectory-series]")).toHaveLength(2);
    for (const day of ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]) {
      expect(traj).toHaveTextContent(day);
    }
    expect(container.querySelector("[data-trajectory-legend='camp-1']")).toHaveTextContent(
      "Q4 Founders",
    );
    expect(container.querySelector("[data-trajectory-legend='camp-1']")).toHaveTextContent("27.7%");
    expect(container.querySelector("[data-trajectory-legend='camp-2']")).toHaveTextContent(
      "RevOps Leaders",
    );
    expect(container.querySelector("[data-trajectory-legend='camp-2']")).toHaveTextContent("17%");
  });

  it("shows No sends yet and Watch states cleanly when appropriate", () => {
    const noSends = populatedHealth({
      trajectory: [],
      deliverability: {
        domain: "acme.example",
        health_score_pct: null,
        total_sent: 0,
        total_bounced: 0,
        bounce_rate_pct: null,
        blocked_bounces: 0,
        spf: "not_checked",
        dkim: "not_checked",
        dmarc: "not_checked",
        inboxes: [
          {
            connection_id: "conn-1",
            provider: "gmail",
            label: "Gmail",
            account: "jordan@acme.example",
          },
        ],
      },
    });
    const { container, redraw } = draw(<SalesHealthShelf health={noSends} />);
    expect(container.querySelector("[data-sales-deliverability]")).toHaveTextContent(
      "No sends yet",
    );
    expect(container.querySelector("[data-deliverability-score]")).toHaveTextContent("--");
    expect(container.querySelector("[data-deliverability-arc]")).toBeNull();
    expect(container.querySelector("[data-deliverability-inboxes='1']")).toHaveTextContent(
      "1 active inbox",
    );
    expect(container.querySelector("[data-sales-trajectory]")).toBeNull();

    const watchHealth = populatedHealth({
      deliverability: {
        ...populatedHealth().deliverability,
        health_score_pct: 91.2,
        bounce_rate_pct: 8.8,
      },
    });
    redraw(<SalesHealthShelf health={watchHealth} />);
    expect(container.querySelector("[data-sales-deliverability]")).toHaveTextContent("Watch");
    expect(container.querySelector("[data-deliverability-score]")).toHaveTextContent("91.2%");
  });
});
