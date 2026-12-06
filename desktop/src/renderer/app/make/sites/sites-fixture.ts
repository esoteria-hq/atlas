// Twelve projects in the demo world, typed as the engine's job cards, for the preview and the
// tests.
import type { CodingJobCard, CodingJobEntry, CodingJobState } from "../../../../contract/generated";

export interface SiteFixture {
  cards: CodingJobCard[];
  summaries: Record<string, string>;
  entries: Record<string, CodingJobEntry[]>;
  pictures: Record<string, string>;
}

const HOUR = 3600;

export function sitesFixture(nowSeconds: number): SiteFixture {
  const cards: CodingJobCard[] = [];
  const summaries: Record<string, string> = {};
  const entries: Record<string, CodingJobEntry[]> = {};
  const pictures: Record<string, string> = {};
  let n = 0;
  const job = (
    project: string,
    title: string,
    state: CodingJobState,
    hoursAgo: number,
    more: Partial<CodingJobCard> = {},
  ): CodingJobCard => {
    n += 1;
    const card: CodingJobCard = {
      id: `site-job-${n}`,
      session_id: `site-chat-${n}`,
      title,
      agent: "atlas",
      where: "cloud_computer",
      project,
      state,
      started_at: nowSeconds - hoursAgo * HOUR,
      ...more,
    };
    cards.push(card);
    return card;
  };
  const screen = (file: string) => {
    const id = `site-pic-${file}`;
    pictures[id] = file;
    return [
      {
        name: `${file}.png`,
        kind: "image" as const,
        bytes: 120_000,
        path: `/work/${file}.png`,
        file_id: id,
      },
    ];
  };
  const changed = (files: number) => ({
    changes: { added: files * 12, removed: files * 2, files },
  });
  const asked = (state: "open" | "merged" | "closed", n: number) => ({
    pull_request: { url: `https://example.invalid/northwind/${n}`, state },
  });

  job("Ops dashboard", "Tasks closed per day, by day", "done", 30, {
    ...changed(4),
    artifacts: screen("ops-dashboard"),
  });
  job("Ops dashboard", "A list of what is due this week", "working", 0.2);
  const plans = job("Pricing page", "Three plans, the middle one marked", "done", 0.5, {
    ...changed(3),
    ...asked("open", 12),
    artifacts: screen("pricing-page"),
  });
  const step = (tool: string, title: string) => ({ tool, status: "completed", title });
  entries[plans.id] = [
    {
      role: "user",
      text: "Show three plans on the pricing page and mark the middle one as the one most teams pick.",
    },
    {
      role: "assistant",
      text: "The page now shows Team, Business and Enterprise side by side. Business is marked and stands a little taller than the other two.",
      steps: [
        step("read", "pricing.tsx"),
        step("edit", "pricing.tsx"),
        step("write", "plan-card.tsx"),
        step("edit", "plans.ts"),
        step("bash", "npm test"),
      ],
    },
  ];
  job("Pricing page", "Prices in US dollars, and what a year saves", "done", 20, {
    ...changed(1),
    ...asked("merged", 10),
  });
  job("Pricing page", "Talk to us for the enterprise plan", "done", 44, {
    ...changed(2),
    ...asked("merged", 8),
  });
  job("Pricing page", "A free trial button on every plan", "failed", 60);
  job("Pricing page", "The first version of the page", "done", 90, {
    ...changed(6),
    ...asked("merged", 4),
  });
  job("Landing page", "A hero that says the close is done in days", "done", 1, {
    ...changed(5),
    artifacts: screen("landing-hero"),
  });
  job("Meeting notes", "Notes from each call, by account", "failed", 2);
  job("Weekly numbers", "This week's sign-ups against last week's", "starting", 3);
  job("Signup form", "Ask for the team's size", "done", 5, {
    ...changed(2),
    artifacts: screen("signup-form"),
  });
  const renewals = job(
    "Renewal tracker",
    "One row a renewal, the soonest first",
    "done",
    26,
    changed(5),
  );
  summaries[renewals.id] =
    "A table of every renewal due in the next 90 days, soonest first, with the account, the owner and the amount. A row turns grey once its renewal is signed.";
  job("Booking page", "Pick a day, then a time", "done", 30, {
    ...changed(3),
    ...asked("merged", 9),
    artifacts: screen("booking-page"),
  });
  job("Status page", "Ninety days of each part, one bar a day", "done", 50, {
    ...changed(2),
    artifacts: screen("status-page"),
  });
  const map = job("Territory map", "Accounts by region on one map", "done", 72, changed(6));
  summaries[map.id] =
    "Every account is a dot on a map of its region; a dot is larger when its open deal is larger.";
  job("Invoice tool", "An invoice with its activity beside it", "done", 96, {
    ...changed(4),
    ...asked("closed", 7),
    artifacts: screen("invoice-tool"),
  });
  job("Team directory", "A card for each person, by team", "done", 120, {
    ...changed(3),
    artifacts: screen("team-directory"),
  });
  job("Team directory", "Search by city", "stopped", 110);
  return { cards, summaries, entries, pictures };
}
