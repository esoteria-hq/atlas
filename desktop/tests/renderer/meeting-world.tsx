// The world meeting.test.tsx opens a meeting's page in.
import { screen, within } from "@testing-library/react";
import type { ChatApi } from "../../src/renderer/api/chat-engine";
import type { MeetingRecord } from "../../src/renderer/api/meeting";
import type { CalendarMeeting } from "../../src/renderer/api/meetings";
import type { PageAnsweredAsk, PageRef } from "../../src/renderer/api/page-ask";
import type { Person } from "../../src/renderer/api/people";
import { FakeDocuments } from "./fake-documents";
import { FakeEngine } from "./fake-engine";
import { FakeMeetings } from "./fake-meetings";
import { FakePeople } from "./fake-people";
import { entryOf, pageOf } from "./fake-rolodex-pages";
import { openMainWindow, railTo } from "./open-main-window";

export const NOW = new Date(2026, 9, 9, 9, 30);
export const at = (day: number, hour: number, minute = 0) => new Date(2026, 9, day, hour, minute);

export const GLOBEX: CalendarMeeting = {
  id: "globex",
  title: "Globex renewal call",
  start: at(9, 14, 30).toISOString(),
  end: at(9, 15).toISOString(),
  attendees: ["Marcus Lee"],
  joinUrl: "https://meet.example/globex",
  brief: { state: "ready", documentId: "pre-globex" },
};
export const ACME: CalendarMeeting = {
  id: "acme",
  title: "Acme check-in",
  start: at(8, 15).toISOString(),
  end: at(8, 15, 45).toISOString(),
  attendees: ["Priya Shah"],
  brief: { state: "absent" },
  recording: { writeUp: { state: "ready" }, transcript: { state: "ready" } },
};
export const RECORD: MeetingRecord = {
  id: "rec-acme",
  title: null,
  startedAt: at(8, 15, 1).getTime(),
  endedAt: at(8, 15, 42).getTime(),
  summary: "Priya takes the multi-year renewal to the board if the price is in writing.",
  decisions: ["Acme moves to a three-year term if the board agrees."],
  risks: [],
  yours: [
    { index: 0, task: "Send the multi-year price in writing", due: "Friday", doer: "atlas" },
    { index: 1, task: "Share the pilot results deck", doer: "atlas", needs: "Which deck?" },
    { index: 2, task: "Call Priya after the board meets", doer: "you" },
  ],
  unconfirmed: [],
  theirs: [{ who: "Priya Shah", task: "Confirm the board date" }],
  unbacked: [],
  visuals: [],
  turns: [
    { atSec: 4, speaker: "Priya Shah", text: "The board wants the renewal settled." },
    { atSec: 21, speaker: "Speaker 2", text: "You'll have it in writing by Friday." },
  ],
};
export const PRIYA: Person = {
  id: "p_priya",
  email: "priya@acme.com",
  name: "Priya Shah",
  company: "Acme",
  relationship: "client",
};
export const MARCUS: Person = {
  id: "p_marcus",
  email: "marcus@globex.com",
  name: "Marcus Lee",
  company: "Globex",
  relationship: "client",
};

export function rolodex() {
  const engine = new FakeEngine();
  for (const [person, slug] of [
    [PRIYA, "priya-shah"],
    [MARCUS, "marcus-lee"],
  ] as const) {
    engine.rolodexPages.add(
      pageOf(
        entryOf({
          path: `people/${slug}.md`,
          name: person.name ?? "",
          company_name: person.company ?? null,
          relationship: "client",
          tab: "clients",
          emails: [person.email],
        }),
        { handles: [person.email] },
      ),
    );
  }
  return engine;
}

export function calendar() {
  const meetings = new FakeMeetings([GLOBEX, ACME]);
  meetings.pages.set("globex", {
    location: "Globex HQ, floor 3",
    agenda: "Renewal terms.\nPricing and seats.",
    record: null,
  });
  meetings.pages.set("acme", { record: RECORD });
  return meetings;
}

export function sources(meetings = calendar(), more = {}) {
  const documents = new FakeDocuments(
    [
      {
        id: "pre-globex",
        kind: "pre",
        title: "Globex renewal call",
        meetingId: "globex",
        hoursAgo: 2,
        sections: [{ key: "context", label: "Context", lines: ["Marcus asked for 15% off."] }],
        sources: {
          records: [
            { title: "Marcus's email about seats", detail: "Tuesday" },
            {
              title: "Globex renewal call invite",
              open: { link: { to: "meeting", id: "globex" } },
            },
          ],
          more: 0,
        },
      },
    ],
    NOW,
  );
  const people = new FakePeople([PRIYA, MARCUS]);
  return { ...people.sources, ...documents.sources, ...meetings.sources, ...more };
}

export const heading = (name: string) => screen.findByRole("heading", { level: 1, name });
export const panel = (name: string) => screen.getByRole("region", { name });
export const chat = () => screen.getByRole("region", { name: "What you asked about this meeting" });

export function keptAsks(answer = "Priya leads procurement.") {
  const kept = new Map<string, PageAnsweredAsk[]>();
  const sources: Partial<ChatApi> = {
    askAboutPage: async (page: PageRef, question: string) => {
      if (page.conversation)
        kept.set(page.conversation, [...(kept.get(page.conversation) ?? []), { question, answer }]);
      return { text: answer, looked: [] };
    },
    keptConversation: async (key: string) => kept.get(key) ?? [],
  };
  return { kept, sources };
}

export function acmeWith(record: Partial<MeetingRecord>, view: { location?: string } = {}) {
  const meetings = calendar();
  meetings.pages.set("acme", { ...view, record: { ...RECORD, ...record } });
  return meetings;
}

export async function openFromSearch(user: User, words: string, group: string) {
  await user.keyboard("{Meta>}k{/Meta}");
  await user.type(screen.getByRole("combobox", { name: "Search" }), words);
  const results = screen.getByRole("listbox", { name: "Results" });
  const options = await within(results).findAllByRole("option", { name: new RegExp(words) });
  const match = options.find((opt) => new RegExp(`^${group}`, "i").test(opt.dataset.group ?? ""));
  if (!match) throw new Error(`no ${group} search option matching ${words}`);
  await user.click(match);
}

export type User = Awaited<ReturnType<typeof openMainWindow>>["user"];

export async function toAcme(user: User, doc = "The write-up") {
  await railTo(user, "Calendar");
  await user.click(await screen.findByRole("button", { name: /^Thursday, October 8/ }));
  await user.click(
    within(screen.getByRole("complementary", { name: "The day" })).getByRole("button", {
      name: new RegExp(doc),
    }),
  );
  await heading("Acme check-in");
}

export async function openAcme(meetings = calendar(), more = {}, doc = "The write-up") {
  const page = await openMainWindow({ engine: rolodex(), sources: sources(meetings, more) });
  await toAcme(page.user, doc);
  return page;
}
