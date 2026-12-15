// Unit tests for shared Work SVG chart primitives and day-one AreaEmptyPreview cards.
import { fireEvent, render, screen, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import {
  AreaEmptyPreview,
  type AreaEmptyPreviewProps,
} from "../../src/renderer/app/work/board/AreaEmptyPreview";
import {
  DonutChart,
  type DonutChartProps,
  type DonutSegment,
  type DonutTone,
  FunnelChart,
  type FunnelChartProps,
  type FunnelStage,
  type FunnelTone,
  RunwayChart,
  type RunwayChartProps,
  type RunwayPoint,
  SideBySideDiff,
  type SideBySideDiffProps,
  type SideBySideDiffRow,
} from "../../src/renderer/components/charts";

describe("FunnelChart", () => {
  it("renders accessible stage list, clamped bar widths, tones, and ink tabular figures", () => {
    const tone: FunnelTone = "grow";
    const stages: FunnelStage[] = [
      { label: "Qualified", value: "$180,000", share: "100%", ratio: 1.2, tone },
      { label: "Proposal", value: "$94,500", share: "53%", ratio: 0.525, tone: "save" },
      { label: "Closed won", value: "$42,000", share: "23%", ratio: 0.233 },
    ];
    const props: FunnelChartProps = {
      title: "Pipeline funnel",
      meta: "Q4 active",
      stages,
    };

    const { container } = render(<FunnelChart {...props} />);

    expect(screen.getByRole("heading", { name: "Pipeline funnel" })).toBeVisible();
    expect(screen.getByText("Q4 active")).toBeVisible();

    const list = screen.getByRole("list", { name: "Pipeline funnel stages" });
    const items = within(list).getAllByRole("listitem");
    expect(items).toHaveLength(3);

    const firstFigure = screen.getByText("$180,000");
    expect(firstFigure).toHaveClass("text-ink", "tabular-nums");
    expect(firstFigure).not.toHaveClass("text-grow", "text-save");

    const bars = container.querySelectorAll<HTMLElement>("[data-funnel-bar]");
    expect(bars).toHaveLength(3);
    expect(bars[0]?.style.width).toBe("100%");
    expect(bars[0]).toHaveClass("bg-grow");
    expect(bars[1]?.style.width).toBe("52.5%");
    expect(bars[1]).toHaveClass("bg-save");
    expect(bars[2]).toHaveClass("bg-ink");
  });

  it("renders a quiet message when there are no stages", () => {
    render(<FunnelChart title="Pipeline funnel" stages={[]} />);
    expect(screen.getByText("No stages to show yet.")).toBeVisible();
  });
});

describe("DonutChart", () => {
  it("renders SVG circle arcs with brand tokens, centered ink KPI, and legend rows", () => {
    const tone: DonutTone = "grow";
    const segments: DonutSegment[] = [
      { label: "Organic", value: "$48,200", share: 0.52, tone },
      { label: "Paid search", value: "$29,400", share: 0.31, tone: "save" },
      { label: "Direct", value: "$11,000", share: 0.12, tone: "ink" },
      { label: "Referral", value: "$4,600", share: 0.05, tone: "muted" },
    ];
    const props: DonutChartProps = {
      title: "Channel mix",
      badge: "30 days",
      centerValue: "$93,200",
      centerLabel: "attributed",
      segments,
    };

    const { container } = render(<DonutChart {...props} />);

    expect(screen.getByRole("heading", { name: "Channel mix" })).toBeVisible();
    expect(screen.getByText("30 days")).toBeVisible();

    const center = container.querySelector("[data-donut-center-value]");
    expect(center).toHaveTextContent("$93,200");
    expect(center).toHaveClass("text-ink", "tabular-nums");
    expect(screen.getByText("attributed")).toBeVisible();

    const arcs = container.querySelectorAll("circle[data-donut-segment]");
    expect(arcs).toHaveLength(4);
    expect(arcs[0]).toHaveAttribute("stroke", "var(--color-grow)");
    expect(arcs[1]).toHaveAttribute("stroke", "var(--color-save)");
    expect(arcs[2]).toHaveAttribute("stroke", "var(--color-ink)");
    expect(arcs[3]).toHaveAttribute("stroke", "var(--color-ink-3)");
    expect(arcs[0]?.getAttribute("stroke-dasharray")).toBeTruthy();
    expect(arcs[1]?.getAttribute("stroke-dashoffset")).not.toBe("0.00");

    const legend = screen.getByRole("list", { name: "Channel mix breakdown" });
    expect(within(legend).getAllByRole("listitem")).toHaveLength(4);
    expect(screen.getByText("$48,200")).toHaveClass("text-ink", "tabular-nums");
    expect(screen.getByText("52%")).toBeVisible();
  });

  it("normalizes percentage shares above 1 cleanly", () => {
    render(
      <DonutChart
        title="Spend split"
        centerValue="$10,000"
        centerLabel="monthly"
        segments={[
          { label: "Cloud", value: "$6,000", share: 60, tone: "grow" },
          { label: "Tools", value: "$4,000", share: 40, tone: "save" },
        ]}
      />,
    );
    expect(screen.getByText("60%")).toBeVisible();
    expect(screen.getByText("40%")).toBeVisible();
  });
});

describe("RunwayChart", () => {
  const POINTS: readonly RunwayPoint[] = [
    { label: "Jan", projected: 420_000, baseline: 420_000 },
    { label: "Feb", projected: 455_000, baseline: 430_000 },
    { label: "Mar", projected: 510_000, baseline: 445_000 },
    { label: "Apr", projected: 580_000, baseline: 460_000 },
  ];

  const usd = (n: number) => `$${n.toLocaleString("en-US")}`;

  it("renders dual-series SVG paths and updates live readout via range slider, click, and hover", () => {
    const props: RunwayChartProps = {
      title: "Cash runway",
      subtitle: "Projected vs baseline",
      points: POINTS,
      formatValue: usd,
    };

    const { container } = render(<RunwayChart {...props} />);

    expect(screen.getByRole("heading", { name: "Cash runway" })).toBeVisible();
    expect(screen.getByText("Projected vs baseline")).toBeVisible();

    const projectedLine = container.querySelector('polyline[data-series="projected"]');
    const baselineLine = container.querySelector('polyline[data-series="baseline"]');
    const liftArea = container.querySelector('polygon[data-series="lift"]');
    expect(projectedLine).toHaveAttribute("stroke", "var(--color-grow)");
    expect(baselineLine).toHaveAttribute("stroke", "var(--color-save)");
    expect(baselineLine).toHaveAttribute("stroke-dasharray", "5 4");
    expect(liftArea).toHaveAttribute("fill", "var(--color-save-soft)");

    const status = screen.getByRole("status");
    expect(status).toHaveTextContent("Apr");
    expect(status).toHaveTextContent("$580,000");
    expect(status).toHaveTextContent("$460,000");
    expect(status).toHaveTextContent("+$120,000");

    const projectedValue = container.querySelector("[data-runway-projected]");
    const baselineValue = container.querySelector("[data-runway-baseline]");
    expect(projectedValue).toHaveClass("text-ink", "tabular-nums");
    expect(baselineValue).toHaveClass("text-ink", "tabular-nums");

    const slider = screen.getByRole("slider", { name: "Cash runway scrubber" });
    fireEvent.change(slider, { target: { value: "1" } });
    expect(status).toHaveTextContent("Feb");
    expect(status).toHaveTextContent("$455,000");
    expect(status).toHaveTextContent("$430,000");
    expect(status).toHaveTextContent("+$25,000");

    const thirdHit = container.querySelector('[data-runway-hit="2"]');
    expect(thirdHit).not.toBeNull();
    if (thirdHit) fireEvent.click(thirdHit);
    expect(status).toHaveTextContent("Mar");
    expect(status).toHaveTextContent("$510,000");

    const firstHit = container.querySelector('[data-runway-hit="0"]');
    expect(firstHit).not.toBeNull();
    if (firstHit) fireEvent.pointerEnter(firstHit);
    expect(status).toHaveTextContent("Jan");
    expect(status).toHaveTextContent("$420,000");
  });

  it("renders a quiet empty state when points are empty", () => {
    render(<RunwayChart title="Cash runway" points={[]} />);
    expect(screen.getByText("No runway points to show yet.")).toBeVisible();
    expect(screen.queryByRole("slider")).toBeNull();
  });
});

describe("SideBySideDiff", () => {
  it("renders left and right cards linked by SVG horizontal connectors with ink dollar numerals", () => {
    const rows: SideBySideDiffRow[] = [
      {
        leftLabel: "Duplicate seats",
        leftAmount: "$2,400/mo",
        rightLabel: "Consolidated plan",
        rightAmount: "$1,100/mo",
      },
      {
        leftLabel: "Legacy analytics",
        leftAmount: "$950/mo",
        rightLabel: "Retired add-on",
        rightAmount: "$0/mo",
      },
    ];
    const props: SideBySideDiffProps = {
      title: "SaaS spend diff",
      badge: "Save $2,250/mo",
      leftTitle: "Current",
      leftTotal: "$3,350",
      rightTitle: "After cleanup",
      rightTotal: "$1,100",
      rows,
      footer: "Based on last 30 days of card statements.",
    };

    const { container } = render(<SideBySideDiff {...props} />);

    expect(screen.getByRole("heading", { name: "SaaS spend diff" })).toBeVisible();
    expect(screen.getByText("Save $2,250/mo")).toBeVisible();
    expect(screen.getByText("Current")).toBeVisible();
    expect(screen.getByText("After cleanup")).toBeVisible();
    expect(screen.getByText("Based on last 30 days of card statements.")).toBeVisible();

    const list = screen.getByRole("list", { name: "SaaS spend diff rows" });
    expect(within(list).getAllByRole("listitem")).toHaveLength(2);

    const connectors = container.querySelectorAll("svg[data-diff-connector]");
    expect(connectors).toHaveLength(2);
    for (const svg of connectors) {
      expect(svg.querySelectorAll("circle")).toHaveLength(2);
      expect(svg.querySelectorAll("line")).toHaveLength(1);
    }

    for (const amount of ["$3,350", "$1,100", "$2,400/mo", "$1,100/mo", "$950/mo", "$0/mo"]) {
      const node = screen.getByText(amount);
      expect(node).toHaveClass("text-ink", "tabular-nums");
      expect(node).not.toHaveClass("text-save", "text-grow");
    }
  });
});

describe("AreaEmptyPreview", () => {
  const BUSINESS_AREAS: readonly AreaEmptyPreviewProps["area"][] = [
    { id: "sales", label: "Sales" },
    { id: "marketing", label: "Marketing" },
    { id: "finance", label: "Finance" },
    { id: "operations", label: "Operations" },
  ];

  it.each(BUSINESS_AREAS)(
    "renders honest schematic preview without fake dollars, data-roving, or autoFocus for $id",
    (area) => {
      const onConnect = vi.fn();
      const { container } = render(<AreaEmptyPreview area={area} onConnect={onConnect} />);

      const card = container.querySelector(`[data-area-empty-preview="${area.id}"]`);
      expect(card).not.toBeNull();
      expect(container.querySelector(`[data-preview-schematic="${area.id}"]`)).not.toBeNull();
      expect(card?.textContent).not.toMatch(/[$€£]\s?\d/);
      expect(container.querySelector("[data-roving]")).toBeNull();
      expect(container.querySelector("[autofocus]")).toBeNull();

      const button = screen.getByRole("button");
      fireEvent.click(button);
      expect(onConnect).toHaveBeenCalledTimes(1);
    },
  );

  it("omits connect button when onConnect is not provided", () => {
    render(<AreaEmptyPreview area={{ id: "sales", label: "Sales" }} />);
    expect(screen.queryByRole("button")).toBeNull();
  });

  it("renders nothing for non-business areas", () => {
    const { container } = render(<AreaEmptyPreview area={{ id: "make", label: "Make" }} />);
    expect(container).toBeEmptyDOMElement();
  });
});
