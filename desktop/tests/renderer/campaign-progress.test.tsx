// A campaign in the chat's task progress: one line saying what it may do, for how many people and
// what it has confirmed sent, with what holds it up; its own Stop stops the job and its campaign.
import { screen, within, waitFor } from "@testing-library/react";
import { expect, it } from "vitest";
import userEvent from "@testing-library/user-event";
import { FakeEngine } from "./fake-engine";
import { openMainWindow } from "./open-main-window";
import { openFromRail } from "./open-session";
import type { TaskView } from "../../src/contract/generated";

it("says a campaign in one line, counting only confirmed sends, with what holds it up", async () => {
  const engine = new FakeEngine();
  engine.seed("acme", [["rep", "Prepare founder outreach"]], "Acme");
  const task: TaskView = {
    id: "task1",
    session_id: "acme",
    instruction: "Prepare founder outreach",
    parent_id: null,
    status: "completed",
    wait_reason: null,
    result: "",
    stop_requested: false,
    iterations: 2,
    spent_usd: 0,
    created_at: 1,
    updated_at: 2,
    campaigns: [
      {
        id: "cmp1",
        revision: 2,
        status: "draft",
        origin_task_id: "task1",
        session_id: "acme",
        plan: {
          name: "Founder outreach",
          mode: "draft",
          audience: "UK software founders",
          desired_count: 200,
          exclusions: ["agencies"],
          tone: "short and friendly",
          cta: "Ask about a call",
          sequence: [],
          routes: [],
          requirements: ["email", "verification", "draft"],
          sender_connection_id: "",
          sender_accounts: [],
          schedule: "",
          timezone: "",
          prospect_list_id: null,
          send_window: null,
          crm_connection_id: "hubspot1",
          crm_sync: true,
        },
        skill_versions: {},
        progress: {
          scheduled: 0,
          people: 200,
          accepted: 10,
          sent: 8,
          delivered: 6,
          replied: 2,
          unresolved: 3,
          crm_pending: 2,
        },
        blockers: ["Resolve three missing email addresses."],
        created_at: 1,
        updated_at: 2,
      },
    ],
  };
  engine.tasks.set("task1", task);
  await openMainWindow({ engine });
  await openFromRail("Acme");
  const campaign = await screen.findByRole("region", { name: "Campaign: Founder outreach" });
  expect(campaign).toHaveTextContent(
    "Campaign Founder outreach · drafts only · 200 people · 8 sent · 2 replied",
  );
  expect(within(campaign).getByText("Resolve three missing email addresses.")).toBeInTheDocument();
  // Accepted isn't sent, and the engine's words stay out.
  expect(campaign).not.toHaveTextContent(/accepted|revision|confirmed delivered/);
  // Escape stops Atlas's own work but never a campaign, so the campaign's line has its own Stop.
  await userEvent.click(within(campaign).getByRole("button", { name: "Stop campaign" }));
  await waitFor(() => expect(engine.requests.some((r) => r.method === "task.stop")).toBe(true));
});

it("says a finished campaign is finished and no longer offers to stop it", async () => {
  const engine = new FakeEngine();
  engine.seed("acme", [["rep", "Run founder outreach"]], "Acme");
  const task: TaskView = {
    id: "task1",
    session_id: "acme",
    instruction: "Run founder outreach",
    parent_id: null,
    status: "completed",
    wait_reason: null,
    result: "",
    stop_requested: false,
    iterations: 4,
    spent_usd: 0,
    created_at: 1,
    updated_at: 2,
    campaigns: [
      {
        id: "cmp1",
        revision: 1,
        status: "completed",
        origin_task_id: "task1",
        session_id: "acme",
        plan: {
          name: "Founder outreach",
          mode: "send",
          audience: "UK software founders",
          desired_count: 2,
          exclusions: [],
          tone: "",
          cta: "",
          sequence: [],
          routes: [],
          requirements: ["email", "draft", "sending"],
          sender_connection_id: "google1",
          sender_accounts: ["rep@acme.com"],
          schedule: "now",
          timezone: "",
          prospect_list_id: null,
          send_window: null,
          crm_connection_id: "",
          crm_sync: true,
        },
        skill_versions: {},
        progress: { people: 2, accepted: 4, sent: 4, replied: 1 },
        blockers: [],
        created_at: 1,
        updated_at: 2,
      },
    ],
  };
  engine.tasks.set("task1", task);
  await openMainWindow({ engine });
  await openFromRail("Acme");
  const campaign = await screen.findByRole("region", { name: "Campaign: Founder outreach" });
  expect(campaign).toHaveTextContent("Campaign Founder outreach · sending · 2 people · finished");
  expect(screen.queryByRole("button", { name: /^Stop/ })).not.toBeInTheDocument();
});
