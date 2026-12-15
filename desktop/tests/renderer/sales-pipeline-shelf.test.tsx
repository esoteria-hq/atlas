// Tests for Sales API hooks, SalesKpiLine, SalesSequenceGuardBanner, and SalesPipelineShelf.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type {
  SalesCampaignsHealth,
  SalesSequenceGuardWarning,
  SalesSummary,
} from "../../src/contract/generated";
import { EngineContext } from "../../src/renderer/api/engine-context";
import { useSalesCampaignsHealth, useSalesSummary } from "../../src/renderer/api/sales";
import {
  SalesKpiLine,
  SalesPipelineShelf,
  SalesSequenceGuardBanner,
} from "../../src/renderer/app/work/board/SalesPipelineShelf";
import type { EngineClient } from "../../src/shared/engine-client";

const POPULATED_SUMMARY: SalesSummary = {
  primary_currency: "USD",
  currencies: [
    {
      currency: "USD",
      in_play_amount: 185_000,
      open_deal_count: 6,
      closing_amount: 65_000,
      closing_deal_count: 2,
    },
  ],
  active_campaigns: 3,
  replies_booked: 7,
  funnel: [
    {
      id: "leads",
      label: "Leads",
      count: 2,
      amount: 30_000,
      currency: "USD",
      share_pct: 16.2,
      source_stages: ["Inbound", "Cold"],
    },
    {
      id: "qualified",
      label: "Qualified",
      count: 1,
      amount: 40_000,
      currency: "USD",
      share_pct: 21.6,
      source_stages: ["Discovery"],
    },
    {
      id: "proposal",
      label: "Proposal",
      count: 1,
      amount: 50_000,
      currency: "USD",
      share_pct: 27,
      source_stages: ["Proposal Sent"],
    },
    {
      id: "closing",
      label: "Closing",
      count: 2,
      amount: 65_000,
      currency: "USD",
      share_pct: 35.1,
      source_stages: ["Contract Review"],
    },
  ],
  deal_mix: [
    {
      key: "acme",
      label: "Acme Corp",
      amount: 85_000,
      currency: "USD",
      share_pct: 46,
      deal_count: 2,
    },
    {
      key: "globex",
      label: "Globex",
      amount: 60_000,
      currency: "USD",
      share_pct: 32,
      deal_count: 2,
    },
    {
      key: "other",
      label: "Other",
      amount: 40_000,
      currency: "USD",
      share_pct: 22,
      deal_count: 2,
    },
  ],
  velocity: [
    {
      week_key: "2026-W47",
      label: "W1",
      total_amount: 120_000,
      deal_count: 4,
      closing_amount: 25_000,
      closing_count: 1,
    },
    {
      week_key: "2026-W48",
      label: "W2",
      total_amount: 145_000,
      deal_count: 5,
      closing_amount: 40_000,
      closing_count: 1,
    },
    {
      week_key: "2026-W49",
      label: "W3",
      total_amount: 162_500,
      deal_count: 5,
      closing_amount: 55_000,
      closing_count: 2,
    },
    {
      week_key: "2026-W50",
      label: "W4",
      total_amount: 185_000,
      deal_count: 6,
      closing_amount: 65_000,
      closing_count: 2,
    },
  ],
  velocity_pct: 14,
  enrichment: {
    enriched: 240,
    personalized: 112,
    replied: 19,
    reply_rate_pct: 17,
    staged_amount: 92_000,
    staged_currency: "USD",
  },
};

describe("SalesKpiLine", () => {
  it("returns null when summary is null or all pipeline and campaign counts are empty", () => {
    const { container: nullContainer } = render(<SalesKpiLine summary={null} />);
    expect(nullContainer).toBeEmptyDOMElement();

    const { container: emptyContainer } = render(
      <SalesKpiLine
        summary={{
          primary_currency: "USD",
          currencies: [
            {
              currency: "USD",
              in_play_amount: 0,
              open_deal_count: 0,
              closing_amount: 0,
              closing_deal_count: 0,
            },
          ],
          active_campaigns: 0,
          replies_booked: 0,
        }}
      />,
    );
    expect(emptyContainer).toBeEmptyDOMElement();
  });

  it("renders per-currency totals in ink tabular-nums without mixing currencies", () => {
    const multiCurrencySummary: SalesSummary = {
      primary_currency: "USD",
      currencies: [
        {
          currency: "EUR",
          in_play_amount: 42_000,
          open_deal_count: 2,
          closing_amount: 18_000,
          closing_deal_count: 1,
        },
        {
          currency: "USD",
          in_play_amount: 185_000,
          open_deal_count: 5,
          closing_amount: 65_000,
          closing_deal_count: 2,
        },
      ],
      active_campaigns: 3,
      replies_booked: 7,
    };

    const { container } = render(<SalesKpiLine summary={multiCurrencySummary} />);
    const bar = container.querySelector("[data-sales-kpi]");
    expect(bar).not.toBeNull();

    const currencyNodes = container.querySelectorAll("[data-sales-kpi-currency]");
    expect(currencyNodes).toHaveLength(2);
    expect(currencyNodes[0]).toHaveAttribute("data-sales-kpi-currency", "USD");
    expect(currencyNodes[0]).toHaveTextContent("$185,000");
    expect(currencyNodes[0]).toHaveClass("font-semibold", "text-ink", "tabular-nums");
    expect(currencyNodes[0]).not.toHaveClass("text-grow", "text-save");

    expect(currencyNodes[1]).toHaveAttribute("data-sales-kpi-currency", "EUR");
    expect(currencyNodes[1]).toHaveTextContent("€42,000");
    expect(currencyNodes[1]).toHaveClass("font-semibold", "text-ink", "tabular-nums");

    // Never naively sums USD + EUR into $227,000 or €227,000.
    expect(bar?.textContent).not.toContain("227,000");
    expect(bar).toHaveTextContent("$185,000");
    expect(bar).toHaveTextContent("€42,000");
    expect(bar).toHaveTextContent("3active campaigns");
    expect(bar).toHaveTextContent("$65,000");
    expect(bar).toHaveTextContent("€18,000");
    expect(bar).toHaveTextContent("7replies booked");
  });

  it("renders when only active campaigns or replies booked are present", () => {
    const { container } = render(
      <SalesKpiLine
        summary={{
          currencies: [],
          active_campaigns: 1,
          replies_booked: 1,
        }}
      />,
    );
    const bar = container.querySelector("[data-sales-kpi]");
    expect(bar).not.toBeNull();
    expect(bar).toHaveTextContent("1active campaign");
    expect(bar).toHaveTextContent("1reply booked");
  });
});

describe("SalesSequenceGuardBanner", () => {
  it("returns null when there are no overlap warnings", () => {
    const { container } = render(<SalesSequenceGuardBanner warnings={[]} />);
    expect(container).toBeEmptyDOMElement();
  });

  it("renders a calm Save-tinted overlap warning for a single company", () => {
    const warnings: SalesSequenceGuardWarning[] = [
      {
        company: "Acme Corp",
        deal_key: "deal-acme-1",
        deal_stage: "Proposal",
        prospect_count: 1,
        sample_names: ["Dana Chen"],
      },
    ];

    const { container } = render(<SalesSequenceGuardBanner warnings={warnings} />);
    const banner = container.querySelector("[data-sales-sequence-guard]");
    expect(banner).not.toBeNull();
    expect(banner).toHaveAttribute("role", "status");
    expect(banner).toHaveClass("bg-save-soft", "border-save-line");
    expect(banner).toHaveTextContent(
      "CRM Sequence Guard: 1 prospect at Acme Corp overlaps an active Proposal deal. (Dana Chen)",
    );
  });

  it("renders a list when multiple companies overlap open deals", () => {
    const warnings: SalesSequenceGuardWarning[] = [
      {
        company: "Acme Corp",
        deal_key: "deal-acme-1",
        deal_stage: "Proposal",
        prospect_count: 2,
      },
      {
        company: "Globex",
        deal_key: "deal-globex-1",
        deal_stage: "Closing",
        prospect_count: 1,
      },
    ];

    render(<SalesSequenceGuardBanner warnings={warnings} />);
    const banner = screen.getByRole("status");
    expect(banner).toHaveTextContent("CRM Sequence Guard (2 overlaps)");
    expect(banner).toHaveTextContent("2 prospects at Acme Corp overlap an active Proposal deal.");
    expect(banner).toHaveTextContent("1 prospect at Globex overlaps an active Closing deal.");
  });
});

describe("SalesPipelineShelf", () => {
  it("returns null when summary is null or all analytics sections are empty", () => {
    const { container: nullContainer } = render(<SalesPipelineShelf summary={null} />);
    expect(nullContainer).toBeEmptyDOMElement();

    const { container: emptyContainer } = render(
      <SalesPipelineShelf
        summary={{
          funnel: [
            { id: "leads", label: "Leads", count: 0, amount: 0, share_pct: 0 },
            { id: "qualified", label: "Qualified", count: 0, amount: 0, share_pct: 0 },
          ],
          deal_mix: [],
          velocity: [
            {
              week_key: "2026-W50",
              label: "W1",
              total_amount: 50_000,
              deal_count: 2,
              closing_amount: 0,
              closing_count: 0,
            },
          ],
          enrichment: null,
        }}
      />,
    );
    expect(emptyContainer).toBeEmptyDOMElement();
  });

  it("renders FunnelChart, DonutChart, and Enrichment strip when populated, and hides Velocity when < 2 points", () => {
    const summaryWithOneWeek: SalesSummary = {
      ...POPULATED_SUMMARY,
      velocity: POPULATED_SUMMARY.velocity?.slice(0, 1) ?? [],
    };

    const { container } = render(<SalesPipelineShelf summary={summaryWithOneWeek} />);

    expect(container.querySelector("[data-sales-pipeline]")).not.toBeNull();
    expect(container.querySelector('[data-chart="funnel"]')).not.toBeNull();
    expect(container.querySelector('[data-chart="donut"]')).not.toBeNull();
    expect(container.querySelector("[data-sales-enrichment]")).not.toBeNull();
    expect(container.querySelector("[data-sales-velocity]")).toBeNull();

    // Funnel displays 4 bucket labels, counts, ink tabular amounts, and source stage caption.
    expect(screen.getByText("Leads (2)")).toBeVisible();
    expect(screen.getByText("Qualified (1)")).toBeVisible();
    expect(screen.getByText("Proposal (1)")).toBeVisible();
    expect(screen.getByText("Closing (2)")).toBeVisible();
    const closingAmt = screen.getByText("$65,000");
    expect(closingAmt).toHaveClass("text-ink", "tabular-nums");
    expect(container.querySelector("[data-sales-funnel-sources]")).toHaveTextContent(
      "Inbound, Cold",
    );

    // Deal Mix displays centered ink total and account slices.
    const center = container.querySelector("[data-donut-center-value]");
    expect(center).toHaveTextContent("$185,000");
    expect(center).toHaveClass("text-ink", "tabular-nums");
    expect(screen.getByText("Acme Corp")).toBeVisible();
    expect(screen.getByText("Globex")).toBeVisible();

    // Enrichment strip displays all 4 steps including reply rate and staged value
    // in ink tabular-nums.
    const enrichmentSection = container.querySelector("[data-sales-enrichment]");
    expect(enrichmentSection).not.toBeNull();
    if (enrichmentSection) {
      expect(within(enrichmentSection as HTMLElement).getByText("240")).toHaveClass(
        "text-ink",
        "tabular-nums",
      );
      expect(within(enrichmentSection as HTMLElement).getByText("112")).toBeVisible();
      expect(within(enrichmentSection as HTMLElement).getByText("19")).toBeVisible();
      expect(within(enrichmentSection as HTMLElement).getByText("17% reply rate")).toBeVisible();
      const staged = within(enrichmentSection as HTMLElement).getByText("$92,000");
      expect(staged).toHaveClass("text-ink", "tabular-nums");
    }
  });

  it("renders VelocityChart when velocity has >= 2 points and updates readout on scrub", () => {
    const { container } = render(<SalesPipelineShelf summary={POPULATED_SUMMARY} />);

    const velocityCard = container.querySelector("[data-sales-velocity]");
    expect(velocityCard).not.toBeNull();

    const pctBadge = container.querySelector("[data-sales-velocity-pct]");
    expect(pctBadge).toHaveTextContent("+14%");

    const readout = container.querySelector("[data-sales-velocity-readout]");
    expect(readout).toHaveTextContent("W4");
    expect(readout).toHaveTextContent("$185,000");
    expect(readout).toHaveTextContent("6 deals");

    const amountNode = container.querySelector("[data-velocity-amount]");
    expect(amountNode).toHaveClass("text-ink", "tabular-nums");
    expect(amountNode).not.toHaveClass("text-grow", "text-save");

    // Pointer hover scrubbing updates readout.
    const secondHit = container.querySelector('[data-velocity-hit="1"]');
    expect(secondHit).not.toBeNull();
    if (secondHit) fireEvent.pointerEnter(secondHit);
    expect(readout).toHaveTextContent("W2");
    expect(readout).toHaveTextContent("$145,000");
    expect(readout).toHaveTextContent("5 deals");

    // Range slider change updates readout.
    const slider = screen.getByRole("slider", { name: "Weekly pipeline velocity scrubber" });
    fireEvent.change(slider, { target: { value: "0" } });
    expect(readout).toHaveTextContent("W1");
    expect(readout).toHaveTextContent("$120,000");
    expect(readout).toHaveTextContent("4 deals");

    // Keyboard scrubbing updates readout.
    fireEvent.keyDown(slider, { key: "ArrowRight" });
    expect(readout).toHaveTextContent("W2");
    fireEvent.keyDown(slider, { key: "End" });
    expect(readout).toHaveTextContent("W4");
    fireEvent.keyDown(slider, { key: "Home" });
    expect(readout).toHaveTextContent("W1");
  });

  it("formats negative velocity_pct cleanly and omits staged value step when absent", () => {
    const summary: SalesSummary = {
      primary_currency: "USD",
      velocity: POPULATED_SUMMARY.velocity?.slice(0, 2) ?? [],
      velocity_pct: -8,
      enrichment: {
        enriched: 50,
        personalized: 20,
        replied: 3,
        reply_rate_pct: 15,
        staged_amount: null,
      },
    };

    const { container } = render(<SalesPipelineShelf summary={summary} />);
    expect(container.querySelector("[data-sales-velocity-pct]")).toHaveTextContent("-8%");
    expect(container.querySelector('[data-enrichment-step="staged"]')).toBeNull();
  });
});

describe("Sales API hooks", () => {
  function renderWithEngine(
    ui: React.ReactElement,
    requestImpl: (method: string, params: unknown) => Promise<unknown>,
  ) {
    const queryClient = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    });
    const fakeEngine = { request: vi.fn(requestImpl) } as unknown as EngineClient;
    return {
      request: fakeEngine.request as ReturnType<typeof vi.fn>,
      ...render(
        <EngineContext.Provider value={fakeEngine}>
          <QueryClientProvider client={queryClient}>{ui}</QueryClientProvider>
        </EngineContext.Provider>,
      ),
    };
  }

  function HookProbe({ asked }: { asked: boolean }) {
    const summary = useSalesSummary(asked);
    const health = useSalesCampaignsHealth(asked);
    return (
      <div>
        <span data-probe-summary="">{summary.data?.active_campaigns ?? "none"}</span>
        <span data-probe-health="">{health.data?.deliverability.domain ?? "none"}</span>
      </div>
    );
  }

  it("stays idle when asked is false and queries both endpoints when asked is true", async () => {
    const healthResult: SalesCampaignsHealth = {
      campaigns: [],
      trajectory: [],
      deliverability: {
        domain: "acme.io",
        spf: "pass",
        dkim: "pass",
        dmarc: "pass",
      },
    };

    const idle = renderWithEngine(<HookProbe asked={false} />, async () => POPULATED_SUMMARY);
    expect(idle.request).not.toHaveBeenCalled();

    const active = renderWithEngine(<HookProbe asked />, async (method) => {
      if (method === "sales.summary") return POPULATED_SUMMARY;
      return healthResult;
    });

    await waitFor(() => {
      expect(active.container.querySelector("[data-probe-summary]")).toHaveTextContent("3");
      expect(active.container.querySelector("[data-probe-health]")).toHaveTextContent("acme.io");
    });

    expect(active.request).toHaveBeenCalledWith("sales.summary", {});
    expect(active.request).toHaveBeenCalledWith("sales.campaigns_health", { check_dns: true });
  });
});
