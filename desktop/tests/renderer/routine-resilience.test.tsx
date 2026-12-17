// Routine pre-flight missing-connector guidance and per-source resilience status banner.
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import {
  type PreflightReportView,
  RoutinePreflightBanner,
  RoutineResilienceBanner,
  type RoutineResilienceView,
} from "../../src/renderer/app/routines/RoutineResilienceBanner";

describe("RoutinePreflightBanner", () => {
  it("renders nothing when pre-flight is ready with no warnings", () => {
    const ready: PreflightReportView = {
      ready: true,
      missing_connectors: [],
      needs_local_device: false,
      blockers: [],
      warnings: [],
    };
    const { container } = render(<RoutinePreflightBanner report={ready} />);
    expect(container).toBeEmptyDOMElement();
  });

  it("shows missing connector guidance and invokes Open Connectors", async () => {
    const user = userEvent.setup();
    const onOpenConnectors = vi.fn();
    const report: PreflightReportView = {
      ready: false,
      missing_connectors: ["slack", "linear"],
      needs_local_device: true,
      blockers: [
        {
          kind: "missing_connector",
          connector_id: "slack",
          label: "Slack",
          message: "Slack is not connected. Connect Slack on Connectors so this routine can run.",
        },
        {
          kind: "local_device_offline",
          connector_id: "local_mac",
          label: "Mac",
          message:
            "Your Mac is offline. Runs requiring local Mac sources will pause until it reconnects.",
        },
      ],
      warnings: [
        "Slack is not connected. Connect Slack on Connectors so this routine can run.",
        "Your Mac is offline. Runs requiring local Mac sources will pause until it reconnects.",
      ],
    };

    render(<RoutinePreflightBanner report={report} onOpenConnectors={onOpenConnectors} />);
    const region = screen.getByRole("status", { name: "Routine pre-flight check" });
    expect(within(region).getByText("Connect missing sources before running")).toBeInTheDocument();
    expect(within(region).getByText(/Slack is not connected/)).toBeInTheDocument();
    expect(within(region).getByText(/Your Mac is offline/)).toBeInTheDocument();

    await user.click(within(region).getByRole("button", { name: "Open Connectors" }));
    expect(onOpenConnectors).toHaveBeenCalledTimes(1);
  });
});

describe("RoutineResilienceBanner", () => {
  it("renders nothing when all sources are healthy", () => {
    const healthy: RoutineResilienceView = {
      routine_id: "r-1",
      auto_pause_recommended: false,
      pause_notice: "",
      needs_reconnect: false,
      active_sources: ["slack", "linear"],
      isolated_sources: [],
      sources: [
        {
          source_key: "slack",
          status: "healthy",
          consecutive_blocks: 0,
          consecutive_transient: 0,
          backoff_until: null,
          isolated_reason: null,
          last_error: "",
          updated_at: 100,
        },
      ],
    };
    const { container } = render(<RoutineResilienceBanner resilience={healthy} />);
    expect(container).toBeEmptyDOMElement();
  });

  it("shows auto-pause alert, reconnect notice, and isolated vs active source chips", async () => {
    const user = userEvent.setup();
    const onResume = vi.fn();
    const onOpenConnectors = vi.fn();
    const degraded: RoutineResilienceView = {
      routine_id: "r-2",
      auto_pause_recommended: true,
      pause_notice:
        "Website blocked this routine 5 times in a row. Paused to avoid lockouts; resume when ready.",
      needs_reconnect: true,
      active_sources: ["slack"],
      isolated_sources: ["https://shop.example.com", "google", "linear"],
      sources: [
        {
          source_key: "slack",
          status: "healthy",
          consecutive_blocks: 0,
          consecutive_transient: 0,
          backoff_until: null,
          isolated_reason: null,
          last_error: "",
          updated_at: 100,
        },
        {
          source_key: "https://shop.example.com",
          status: "paused_recommended",
          consecutive_blocks: 5,
          consecutive_transient: 0,
          backoff_until: 500,
          isolated_reason: "auto_paused_blocked",
          last_error: "403 challenge",
          updated_at: 100,
        },
        {
          source_key: "google",
          status: "needs_reconnect",
          consecutive_blocks: 0,
          consecutive_transient: 0,
          backoff_until: null,
          isolated_reason: "auth_failed",
          last_error: "invalid_grant",
          updated_at: 100,
        },
        {
          source_key: "linear",
          status: "backoff",
          consecutive_blocks: 0,
          consecutive_transient: 2,
          backoff_until: 220,
          isolated_reason: null,
          last_error: "HTTP 429",
          updated_at: 100,
        },
      ],
    };

    render(
      <RoutineResilienceBanner
        resilience={degraded}
        onResume={onResume}
        onOpenConnectors={onOpenConnectors}
      />,
    );

    const alert = screen.getByRole("alert");
    expect(
      within(alert).getByText(/Website blocked this routine 5 times in a row/),
    ).toBeInTheDocument();
    await user.click(within(alert).getByRole("button", { name: "Resume routine" }));
    expect(onResume).toHaveBeenCalledTimes(1);

    await user.click(screen.getByRole("button", { name: "Reconnect" }));
    expect(onOpenConnectors).toHaveBeenCalledTimes(1);

    const list = screen.getByRole("list", { name: "Source health status" });
    expect(within(list).getByText("slack: active")).toBeInTheDocument();
    expect(
      within(list).getByText("https://shop.example.com: paused (5 blocks)"),
    ).toBeInTheDocument();
    expect(within(list).getByText("google: reconnect needed")).toBeInTheDocument();
    expect(within(list).getByText("linear: backing off (2)")).toBeInTheDocument();
  });
});
