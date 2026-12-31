// Sample documents for development (see sample.ts): a week of what Atlas writes, dated from now.
import { dayKeyIn } from "../../src/renderer/lib/time";
import type {
  DocSummary,
  DocumentsList,
  OpenDocument,
  ReaderSection,
} from "../../src/renderer/api/documents";
import { onTheirClock, SAMPLE_ZONE } from "./sample-dates";

interface SampleDoc extends Omit<DocSummary, "at" | "forDate" | "readAt"> {
  /** Hours before now that Atlas wrote it. */
  hoursAgo: number;
  read?: boolean;
  sections: ReaderSection[];
  briefId?: string;
  from?: string;
  taskId?: string;
  meetingId?: string | null;
  startsAt?: string;
  notAMeeting?: boolean;
}

const SAMPLES: SampleDoc[] = [
  {
    id: "brief-today",
    taskId: "brief-morning",
    kind: "morning",
    title: "Two renewals need you today",
    line: "Acme's board meets at 2 pm; Globex is waiting on terms.",
    points: [
      "Call Priya at Acme before their 2 pm board meeting.",
      "Send Globex the revised renewal terms.",
      "Northwind went quiet for nine days.",
    ],
    hoursAgo: 2,
    sources: {
      records: [
        {
          title: "Re: Acme renewal",
          detail: "Priya Shah, Tuesday",
          open: { url: "https://mail.google.com/" },
        },
        {
          title: "Pipeline check",
          detail: "this morning",
          open: { link: { to: "document", id: "routine-pipeline" } },
        },
        {
          title: "Globex terms v3",
          detail: "Marcus Lee, yesterday",
          open: { url: "https://mail.google.com/" },
        },
      ],
      more: 4,
    },
    sections: [
      {
        key: "lead",
        label: "Top priority",
        lines: [
          "Call Priya at Acme before their board meets at 2 pm.",
          "She asked for the multi-year price in writing on Tuesday and hasn't heard back.",
        ],
      },
      {
        key: "first_move",
        label: "First move",
        lines: ["Send Globex the revised renewal terms; Marcus asked for them by end of day."],
      },
      {
        key: "needs_you",
        label: "Waiting on you",
        lines: ["Approve the follow-up to Contoso.", "Pick a time for the Fabrikam demo."],
      },
      {
        key: "the_day",
        label: "Schedule",
        lines: ["10:00 Pipeline review with Sam.", "2:30 Globex renewal call.", "4:00 Free."],
      },
      {
        key: "watching",
        label: "Heads-up",
        lines: ["Northwind went quiet for nine days after the pricing call."],
      },
    ],
  },
  {
    id: "brief-yesterday",
    kind: "morning",
    title: "Globex wants new terms",
    line: "Marcus pushed back on the price; the rest of the day is quiet.",
    hoursAgo: 26,
    read: true,
    sections: [
      { key: "lead", label: "Top priority", lines: ["Answer Marcus at Globex about the price."] },
      { key: "the_day", label: "Schedule", lines: ["11:00 Team standup.", "3:00 Acme check-in."] },
    ],
  },
  {
    id: "brief-two-days",
    kind: "morning",
    title: "A quiet start to the week",
    line: "Nothing urgent; three deals to nudge.",
    hoursAgo: 50,
    read: true,
    sections: [{ key: "lead", label: "Top priority", lines: ["Nudge the three quiet deals."] }],
  },
  {
    id: "review-week",
    kind: "routine",
    title: "Week 41: two deals moved, one stalled",
    from: "Weekly pipeline",
    line: "Acme and Contoso moved forward; Northwind stalled after pricing.",
    points: ["Acme moved to legal review.", "Contoso signed the pilot.", "Northwind stalled."],
    hoursAgo: 20,
    sections: [
      {
        key: "body",
        label: "The review",
        md: "**Moved:** Acme to legal review, Contoso signed the pilot.\n\n**Stalled:** Northwind, nine days quiet after the pricing call.\n\n**Next week:** close Globex terms, restart Northwind.",
      },
    ],
  },
  {
    id: "pre-globex",
    kind: "pre",
    meetingId: "m-globex",
    title: "Globex renewal call",
    line: "Marcus Lee and two from procurement; they want a lower price.",
    startsAt: onTheirClock(0, 14, 30),
    hoursAgo: 1,
    sections: [
      {
        key: "context",
        label: "Context",
        lines: [
          "Renewal of 120 seats, up for March.",
          "Marcus asked for 15% off in his last email.",
        ],
      },
      {
        key: "left",
        label: "Where you left it",
        lines: ["You promised revised terms by today."],
      },
    ],
  },
  {
    id: "post-acme",
    kind: "post",
    meetingId: "m-acme",
    title: "Acme check-in",
    line: "Priya wants the multi-year price in writing.",
    hoursAgo: 22,
    read: true,
    briefId: "pre-acme",
    sections: [
      {
        key: "summary",
        label: "Summary",
        md: "Priya is ready to take the multi-year deal to her board if the price is in writing.",
      },
      { key: "decisions", label: "Decisions", lines: ["Three-year term, paid annually."] },
      {
        key: "actions",
        label: "Next steps",
        lines: ["Send the multi-year price · You · due Friday", "Legal may slow the signature."],
      },
    ],
  },
  {
    id: "pre-acme",
    kind: "pre",
    meetingId: "m-acme",
    title: "Acme check-in",
    line: "Priya Shah; the board meets next week.",
    hoursAgo: 25,
    read: true,
    sections: [{ key: "context", label: "Context", lines: ["Priya leads procurement at Acme."] }],
  },
  {
    id: "routine-pipeline",
    kind: "routine",
    title: "Pipeline check",
    from: "Pipeline check",
    line: "Four deals with no next step; one past its close date.",
    hoursAgo: 4,
    read: true,
    sections: [
      {
        key: "report",
        label: "The report",
        md: "- **Northwind**: no next step, 9 days quiet\n- **Fabrikam**: demo not booked\n- **Tailspin**: close date passed on Oct 2\n- **Wingtip**: no owner on their side",
      },
      {
        key: "files",
        label: "Its files",
        files: [
          { id: "file-check", name: "pipeline-check.pdf" },
          { id: "file-acme-notes", name: "acme-call-notes.md" },
          { id: "file-check-sheet", name: "pipeline-check.xlsx" },
        ],
      },
    ],
  },
  {
    id: "doc-territory",
    kind: "document",
    title: "Territory plan for Q4",
    from: "Q4 planning",
    line: "The accounts to focus on, and why.",
    hoursAgo: 75,
    read: true,
    sections: [
      {
        key: "report",
        label: "The document",
        md: "Focus on the **eight accounts** that renew before March, then the three expansions.",
      },
    ],
  },
];

const summaryOf = (sample: SampleDoc): DocSummary => {
  const {
    id,
    kind,
    title,
    line,
    points,
    from,
    startsAt,
    notAMeeting,
    meetingId,
    sources,
    taskId,
    hoursAgo,
    read,
  } = sample;
  const at = new Date(Date.now() - hoursAgo * 3_600_000);
  const meeting = {
    ...(meetingId !== undefined ? { id: meetingId } : {}),
    ...(startsAt !== undefined ? { startsAt } : {}),
    ...(notAMeeting !== undefined ? { notAMeeting } : {}),
  };
  const origin = {
    ...(from !== undefined ? { from } : {}),
    ...(taskId !== undefined ? { taskId } : {}),
  };
  return {
    id,
    kind,
    title,
    line,
    ...(points !== undefined ? { points } : {}),
    ...(sources !== undefined ? { sources } : {}),
    ...(Object.keys(meeting).length ? { meeting } : {}),
    ...(Object.keys(origin).length ? { origin } : {}),
    at: at.toISOString(),
    forDate: dayKeyIn(at, SAMPLE_ZONE),
    readAt: read ? at.toISOString() : null,
  };
};

const readIds = new Set<string>();
const WEEK_MS = 7 * 86_400_000;

function summaries(): DocSummary[] {
  return SAMPLES.map(summaryOf)
    .map((doc) => (readIds.has(doc.id) ? { ...doc, readAt: new Date().toISOString() } : doc))
    .sort((a, b) => b.at.localeCompare(a.at));
}

export async function sampleDocuments(): Promise<DocumentsList> {
  const documents = summaries();
  const today = dayKeyIn(Date.now(), SAMPLE_ZONE);
  const unread = documents.filter((doc) => !doc.readAt);
  return {
    documents,
    today,
    counts: {
      today: documents.filter((doc) => doc.forDate === today).length,
      unread: unread.filter((doc) => Date.now() - Date.parse(doc.at) <= WEEK_MS).length,
    },
  };
}

export async function sampleDocument(id: string): Promise<OpenDocument | null> {
  const sample = SAMPLES.find((doc) => doc.id === id);
  const document = summaries().find((doc) => doc.id === id);
  if (!sample || !document) return null;
  const sameKind = summaries()
    .filter((doc) => doc.kind === document.kind)
    .sort((a, b) => a.at.localeCompare(b.at));
  const at = sameKind.findIndex((doc) => doc.id === id);
  const step = (doc: DocSummary | undefined) => doc && { id: doc.id, at: doc.at };
  const earlier = step(sameKind[at - 1]);
  const later = step(sameKind[at + 1]);
  return {
    document,
    sections: sample.sections,
    ...(earlier !== undefined ? { earlier } : {}),
    ...(later !== undefined ? { later } : {}),
    ...(sample.briefId !== undefined ? { briefId: sample.briefId } : {}),
  };
}

export async function sampleMarkRead(id: string): Promise<string> {
  readIds.add(id);
  return new Date().toISOString();
}
