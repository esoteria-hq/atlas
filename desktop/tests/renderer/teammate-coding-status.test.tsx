// Teammate live Coding status across the sidebar rail, folded Team menu, chat header, and
// TeammateDetailsView profile subline.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import type { ReactNode } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { TeammateView } from "../../src/contract/generated";
import { EngineContext } from "../../src/renderer/api/engine-context";
import { TeammateHeader } from "../../src/renderer/app/session/TeammateHeader";
import { TeammateDetailsView } from "../../src/renderer/app/teammates/TeammateDetailsView";
import { createNavigator, NavigatorContext } from "../../src/renderer/store/nav";
import type { EngineClient } from "../../src/shared/engine-client";
import { FakeEngine } from "./fake-engine";
import { openMainWindow } from "./open-main-window";

afterEach(() => {
  localStorage.clear();
  sessionStorage.clear();
});

function buildTeammate(overrides: Partial<TeammateView> = {}): TeammateView {
  return {
    id: "tm_proto",
    name: "Proto Bot",
    label: "Engineering",
    description: "Ships verified code changes.",
    avatar_color: "cobalt",
    avatar_shape: "circle",
    is_primary: false,
    hidden: false,
    pinned: false,
    session_id: "session-proto",
    model_override: null,
    effort_override: null,
    created_by_teammate_id: null,
    created_at: 0,
    updated_at: 0,
    memory_count: 0,
    routine_count: 0,
    skill_count: 0,
    template_slug: null,
    working: false,
    waiting_count: 0,
    coding_count: 0,
    last_activity_at: null,
    ...overrides,
  };
}

function renderWithAppContext(ui: ReactNode) {
  const queries = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const navigator = createNavigator("home");
  const once = vi.fn().mockImplementation((method: string) => {
    if (method === "teammate.code_sessions") return Promise.resolve({ sessions: [] });
    if (method === "teammate.memories") return Promise.resolve({ memories: [] });
    if (method === "routine.list") return Promise.resolve({ routines: [] });
    return Promise.resolve({});
  });
  const client = { once } as unknown as EngineClient;
  return render(
    <QueryClientProvider client={queries}>
      <EngineContext value={client}>
        <NavigatorContext value={navigator}>{ui}</NavigatorContext>
      </EngineContext>
    </QueryClientProvider>,
  );
}

describe("RailTeam coding status", () => {
  it("shows Coding text and accessible label when coding_count > 0, including in folded Team menu", async () => {
    const engine = new FakeEngine();
    engine.teammates.teammates.push(
      buildTeammate({
        working: true,
        coding_count: 1,
      }),
    );

    const { user } = await openMainWindow({ engine });
    const rail = screen.getByRole("navigation", { name: "Atlas" });
    const team = await within(rail).findByRole("list", { name: "Team" });

    const row = within(team)
      .getAllByRole("listitem")
      .find((item) => item.getAttribute("data-teammate-row") === "tm_proto") as HTMLElement;
    expect(row).toBeDefined();

    const button = within(row).getByRole("button", { name: "Proto Bot, coding" });
    expect(button).toBeVisible();
    const codingLabel = row.querySelector<HTMLElement>("[data-teammate-coding]");
    expect(codingLabel).not.toBeNull();
    expect(codingLabel).toHaveTextContent("Coding");
    expect(row.querySelector("[data-teammate-mark] [data-teammate-working]")).not.toBeNull();

    await user.click(within(rail).getByRole("button", { name: "Collapse sidebar" }));
    await user.click(within(rail).getByRole("button", { name: "Team" }));
    const menu = await screen.findByRole("menu");
    const protoItem = within(menu).getByRole("menuitem", { name: /Proto Bot/ });
    const foldedCoding = protoItem.querySelector<HTMLElement>("[data-teammate-coding]");
    expect(foldedCoding).not.toBeNull();
    expect(foldedCoding).toHaveTextContent("Coding");
  });

  it("hides Coding when coding_count is 0", async () => {
    const engine = new FakeEngine();
    engine.teammates.teammates.push(buildTeammate({ coding_count: 0 }));

    await openMainWindow({ engine });
    const rail = screen.getByRole("navigation", { name: "Atlas" });
    const team = await within(rail).findByRole("list", { name: "Team" });

    const row = within(team)
      .getAllByRole("listitem")
      .find((item) => item.getAttribute("data-teammate-row") === "tm_proto") as HTMLElement;
    expect(within(row).getByRole("button", { name: "Proto Bot" })).toBeVisible();
    expect(row.querySelector("[data-teammate-coding]")).toBeNull();
  });

  it("prioritizes waiting count over Coding when waiting_count > 0", async () => {
    const engine = new FakeEngine();
    engine.teammates.teammates.push(
      buildTeammate({
        working: true,
        coding_count: 2,
        waiting_count: 3,
      }),
    );

    await openMainWindow({ engine });
    const rail = screen.getByRole("navigation", { name: "Atlas" });
    const team = await within(rail).findByRole("list", { name: "Team" });

    const row = within(team)
      .getAllByRole("listitem")
      .find((item) => item.getAttribute("data-teammate-row") === "tm_proto") as HTMLElement;
    expect(within(row).getByRole("button", { name: "Proto Bot, 3 waiting" })).toBeVisible();
    expect(within(row).getByText("3")).toBeVisible();
    expect(row.querySelector("[data-teammate-coding]")).toBeNull();
  });
});

describe("TeammateHeader coding status", () => {
  it("shows Coding pill with WorkingDots when coding_count is 1", () => {
    renderWithAppContext(
      <TeammateHeader teammate={buildTeammate({ coding_count: 1 })} working={false} />,
    );

    const pill = document.querySelector<HTMLElement>("[data-teammate-coding-status]");
    expect(pill).not.toBeNull();
    expect(pill).toHaveTextContent("Coding");
    expect(pill?.querySelector("[data-working-dots]")).not.toBeNull();
    expect(document.querySelector("[data-teammate-mark] [data-teammate-working]")).not.toBeNull();
  });

  it("shows Coding · 2 when coding_count is 2", () => {
    renderWithAppContext(
      <TeammateHeader teammate={buildTeammate({ coding_count: 2 })} working={false} />,
    );

    const pill = document.querySelector<HTMLElement>("[data-teammate-coding-status]");
    expect(pill).not.toBeNull();
    expect(pill).toHaveTextContent("Coding · 2");
  });

  it("hides the Coding pill when coding_count is 0", () => {
    renderWithAppContext(
      <TeammateHeader teammate={buildTeammate({ coding_count: 0 })} working={false} />,
    );

    expect(document.querySelector("[data-teammate-coding-status]")).toBeNull();
  });
});

describe("TeammateDetailsView coding status", () => {
  it("appends · Coding to the profile subline when coding_count is 1", async () => {
    renderWithAppContext(
      <TeammateDetailsView teammate={buildTeammate({ coding_count: 1, routine_count: 0 })} />,
    );

    const profile = document.querySelector<HTMLElement>('[data-bento-card="profile"]');
    expect(profile).not.toBeNull();
    await waitFor(() => {
      expect(within(profile as HTMLElement).getByText("0 active routines · Coding")).toBeVisible();
    });
  });

  it("appends · Coding · 2 when coding_count is 2 and omits it when coding_count is 0", async () => {
    const first = renderWithAppContext(
      <TeammateDetailsView teammate={buildTeammate({ coding_count: 2, routine_count: 1 })} />,
    );
    const firstProfile = document.querySelector<HTMLElement>('[data-bento-card="profile"]');
    await waitFor(() => {
      expect(
        within(firstProfile as HTMLElement).getByText("1 active routine · Coding · 2"),
      ).toBeVisible();
    });
    first.unmount();

    renderWithAppContext(
      <TeammateDetailsView teammate={buildTeammate({ coding_count: 0, routine_count: 0 })} />,
    );
    const secondProfile = document.querySelector<HTMLElement>('[data-bento-card="profile"]');
    await waitFor(() => {
      expect(within(secondProfile as HTMLElement).getByText("0 active routines")).toBeVisible();
    });
  });
});
