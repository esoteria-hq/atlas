// The fake engine's real calendar and retained transcript API for testing production page wiring,
// and acting on a write-up: Tell Atlas, the rep's verdict, and a rewrite with its Undo.
import type {
  AnsweredAsk,
  ApprovalCard,
  BriefParams,
  BusySpan,
  CalendarAccount,
  Meeting,
  Recording,
  WriteUpParts,
} from "../../src/contract/generated";
import type { FakeEngine } from "./fake-engine";

export class FakeMeetingEngine {
  meetings: Meeting[] = [];
  accounts: CalendarAccount[] = [];
  selected: string | null = null;
  /** The provider failed: calendar.list keeps the saved recordings and says why. */
  problem: string | null = null;
  /** The provider returned only part of the range asked. */
  incomplete = false;
  /** Guests' busy times as calendar.free_busy gives them; a guest not here is one Atlas can't
   * see. */
  guestBusy = new Map<string, BusySpan[]>();
  /** The rep's busy times on their calendars besides the one calendar.list reads. */
  otherBusy: BusySpan[] = [];
  /** The rep's calendars calendar.free_busy couldn't read, named: the read is partial. */
  busyProblems: string[] = [];
  /** Set to refuse calendar.offer and calendar.send_link with this reason, as the engine refuses
   * a time already past or a guest left out of every draft. */
  draftRefusal: string | null = null;
  records = new Map<string, Recording>();
  history = new Map<string, AnsweredAsk[]>();
  chatSessions = new Map<string, string>();
  startTask: { sessionId: string; taskId: string } | null = null;
  reply = "The buyer asked for the quote on Friday.";
  /** How `write_up.tell` answers: filed (the promise's task is going), or busy. */
  tell: "filed" | "busy" = "filed";
  /** What a rewrite writes; it lands at once. Null refuses rewrites. */
  rewrite: Omit<WriteUpParts, "write_up_id"> | null = null;
  /** The write-up each rewritten recording replaced, by recording id, for Undo. */
  private readonly replaced = new Map<string, WriteUpParts>();
  constructor(private readonly engine: FakeEngine) {}

  /** An email card the engine drafted itself, in a hidden session of its own. */
  private emailCard(to: string[], subject: string, body: string): ApprovalCard {
    const id = `drafted-${this.engine.cards.size + 1}`;
    return {
      id,
      session_id: `hidden-${id}`,
      kind: "email.send",
      account: this.accounts[0]?.address ?? "rep@example.com",
      summary: `Email to ${to.join(", ")}: ${subject}`,
      status: "pending",
      edited: false,
      problem: null,
      link: null,
      email: { to, cc: [], bcc: [], subject, body, thread_id: null },
      calendar: null,
      request: null,
      slack: null,
      crm: null,
      note: null,
      text_message: null,
      spend: null,
      app_action: null,
      campaign: null,
      app_launch: null,
      browser: null,
      finance: null,
      purchase: null,
      value: null,
      proposed_at: Date.now() / 1000,
      click_only: false,
      yes_word: "Send",
      place: "approvals",
      category: "answer",
    };
  }
  readonly handlers: Pick<
    FakeEngine["handlers"],
    | "calendar.list"
    | "calendar.select"
    | "calendar.create"
    | "calendar.free_busy"
    | "calendar.offer"
    | "calendar.send_link"
    | "meeting.get"
    | "meeting.ask"
    | "meeting.history"
    | "recording.register"
    | "recording.rename"
    | "recording.retry"
    | "transcript.download"
    | "transcript.rename-speaker"
    | "write_up.tell"
    | "write_up.rate"
    | "write_up.rewrite"
    | "write_up.undo_rewrite"
  > = {
    "calendar.list": ({ start, end }, { answer }) =>
      answer({
        calendar: this.accounts.length ? "connected" : "off",
        connection_id: this.selected ?? this.accounts[0]?.id,
        accounts: this.accounts,
        meetings: this.problem
          ? []
          : this.meetings.filter(
              (m) => Date.parse(m.start) < Date.parse(end) && Date.parse(m.end) > Date.parse(start),
            ),
        incomplete: this.incomplete,
        calendar_problem: this.problem,
      }),
    "calendar.free_busy": ({ start, end, attendees, connection_id }, { answer }) => {
      const within = (s: BusySpan) =>
        Date.parse(s.start) < Date.parse(end) && Date.parse(s.end) > Date.parse(start);
      // As the provider's free/busy: a meeting the rep declined leaves its time free.
      const own = this.meetings
        .filter((m) => !m.declined)
        .map((m) => ({ start: m.start, end: m.end }));
      const seen = !this.problem && this.accounts.length > 0;
      answer({
        connection_id: connection_id ?? this.selected ?? this.accounts[0]?.id,
        mine: seen ? [...own, ...this.otherBusy].filter(within) : null,
        guests: Object.fromEntries(
          (attendees ?? []).map((a) => [a, this.guestBusy.get(a)?.filter(within) ?? null]),
        ),
        problems: this.busyProblems,
        incomplete: !seen || this.busyProblems.length > 0,
      });
    },
    // The engine drafts the email as a card and answers with it; every socket then hears of it.
    "calendar.offer": ({ guests, blocks, duration_minutes }, { answer, refuse }) => {
      if (this.draftRefusal) return refuse({ code: -32602, message: this.draftRefusal });
      const times = blocks.map((b) => `- ${new Date(b.start).toString()}`).join("\n");
      const card = this.emailCard(
        guests,
        `Times for a ${duration_minutes}-minute call`,
        `Hi,\n\nWould one of these times work?\n\n${times}\n\nBest,\nRowan`,
      );
      answer({ offer_id: `offer-${card.id}`, card });
      this.engine.waiting(card);
    },
    "calendar.send_link": ({ meeting_id, people }, { answer, refuse }) => {
      if (this.draftRefusal) return refuse({ code: -32602, message: this.draftRefusal });
      const meeting = this.meetings.find((m) => m.id === meeting_id);
      const title = meeting?.title || "the call";
      const link = meeting?.join_url ?? "https://meet.google.com/abc-defg-hij";
      const card = this.emailCard(
        people,
        `Link for ${title}`,
        `Hi,\n\nHere's the link for ${title}:\n${link}\n\nSee you then,\nRowan`,
      );
      answer({ card });
      this.engine.waiting(card);
    },
    "calendar.select": ({ connection_id }, { answer }) => {
      this.selected = connection_id;
      answer({ connection_id });
    },
    "calendar.create": (params, { answer }) => {
      const attendees = params.attendees ?? [];
      // The engine's floor: a spoken invite to more than ten waits on its card.
      if (params.by === "spoken" && attendees.length > 10) {
        const card: ApprovalCard = {
          ...this.emailCard(attendees, params.title, ""),
          kind: "calendar.change",
          summary: `Invite ${attendees.join(", ")}: ${params.title}`,
          email: null,
          calendar: {
            action: "create",
            title: params.title,
            start: params.start,
            end: params.end,
            attendees,
            location: params.location ?? "",
            description: params.agenda ?? "",
            response: null,
          },
        };
        answer({ meeting: null, card });
        this.engine.waiting(card);
        return;
      }
      const meeting: Meeting = {
        brief_state: "absent",
        write_up_state: "absent",
        ...params,
        id: `created-${this.meetings.length}`,
        attendees: params.attendees ?? [],
        transcript_state: "absent",
        join_url: params.conference ? "https://meet.google.com/abc-defg-hij" : null,
      };
      this.meetings.push(meeting);
      answer({ meeting });
    },
    "meeting.get": ({ meeting_id }, { answer }) =>
      answer({
        meeting: this.meetings.find((m) => m.id === meeting_id),
        recording: this.records.get(meeting_id),
      }),
    "meeting.ask": ({ meeting_id, text }, { answer }) => {
      if (this.startTask) {
        this.chatSessions.set(meeting_id, this.startTask.sessionId);
        answer({
          text: "",
          status: "streaming",
          session_id: this.startTask.sessionId,
          task_id: this.startTask.taskId,
        });
        return;
      }
      const asks = this.history.get(meeting_id) ?? [];
      asks.push({ question: text, answer: this.reply });
      this.history.set(meeting_id, asks);
      answer({ text: this.reply, status: "complete" });
    },
    "meeting.history": ({ meeting_id }, { answer }) =>
      answer({
        asks: this.history.get(meeting_id) ?? [],
        session_id: this.chatSessions.get(meeting_id),
      }),
    "recording.rename": ({ recording_id, title }, { answer, refuse }) => {
      const record = [...this.records.values()].find((r) => r.id === recording_id);
      const meeting = this.meetings.find((m) => m.id === record?.meeting_id);
      if (!record || !meeting) return refuse({ code: -32602, message: "Unknown recording." });
      record.title = title;
      meeting.title = title;
      answer({ recording: record, meeting });
    },
    "recording.register": (_params, { refuse }) =>
      refuse({ code: -32602, message: "A renderer does not register audio." }),
    "recording.retry": ({ recording_id }, { answer, refuse }) => {
      const record = [...this.records.values()].find((r) => r.id === recording_id);
      if (!record) return refuse({ code: -32602, message: "Unknown recording." });
      record.state = "pending";
      answer({ recording: record });
    },
    "transcript.download": ({ recording_id }, { answer, refuse }) => {
      const record = [...this.records.values()].find((r) => r.id === recording_id);
      if (!record) return refuse({ code: -32602, message: "Unknown recording." });
      answer({
        name: "Buyer call transcript.txt",
        text: record.turns?.map((t) => `${t.speaker}: ${t.text}`).join("\n") ?? "",
      });
    },
    "transcript.rename-speaker": ({ recording_id, from_name, to_name }, { answer, refuse }) => {
      const record = [...this.records.values()].find((r) => r.id === recording_id);
      if (!record) return refuse({ code: -32602, message: "Unknown recording." });
      record.turns = record.turns?.map((t) => ({
        ...t,
        speaker: t.speaker === from_name ? to_name : t.speaker,
      }));
      answer({ recording: record });
    },
    "write_up.tell": ({ recording_id, index }, { answer, refuse }) => {
      const promise = this.recording(recording_id)?.write_up?.promises.find(
        (p) => p.index === index,
      );
      if (!promise || promise.whose !== "user")
        return refuse({ code: -32602, message: "Atlas files only your own promises." });
      if (this.tell === "busy") return answer({ status: "busy" });
      promise.filed = "pending";
      answer({ status: "filed", session_id: "promise-chat", task_id: "promise-task" });
    },
    "write_up.rate": ({ recording_id, verdict }, { answer, refuse }) => {
      const parts = this.recording(recording_id)?.write_up;
      if (!parts) return refuse({ code: -32602, message: "No write-up to rate." });
      parts.verdict = verdict;
      answer({ verdict });
    },
    "write_up.rewrite": ({ recording_id }, { answer, refuse }) => {
      const record = this.recording(recording_id);
      const meeting = this.meetings.find((m) => m.id === record?.meeting_id);
      if (meeting?.write_up_state === "failed") {
        // As the engine does, the write-up it couldn't write is tried again.
        meeting.write_up_state = "drafting";
        return answer({ meeting_id: meeting.id, document_id: "stuck-write-up", task_id: "stuck" });
      }
      if (!record?.write_up || !meeting || !this.rewrite)
        return refuse({ code: -32602, message: "There's no write-up yet." });
      this.replaced.set(recording_id, record.write_up);
      const id = `${record.write_up.write_up_id}-rewrite`;
      record.write_up = { ...this.rewrite, write_up_id: id, rewritten: true };
      meeting.write_up_id = id;
      answer({ meeting_id: meeting.id, document_id: id, task_id: "rewrite-task" });
    },
    "write_up.undo_rewrite": ({ recording_id }, { answer, refuse }) => {
      const record = this.recording(recording_id);
      const meeting = this.meetings.find((m) => m.id === record?.meeting_id);
      const earlier = this.replaced.get(recording_id);
      if (!record || !meeting || !earlier)
        return refuse({ code: -32602, message: "There is no earlier write-up to put back." });
      this.replaced.delete(recording_id);
      record.write_up = earlier;
      meeting.write_up_id = earlier.write_up_id;
      answer({ write_up_id: earlier.write_up_id });
    },
  };

  /** `brief.generate` for a meeting whose brief Atlas couldn't write tries it again; any other
   * generation is unscripted. */
  tryBriefAgain(
    params: BriefParams,
    { answer, refuse }: Parameters<FakeEngine["handlers"]["brief.generate"]>[1],
  ): void {
    const meeting = this.meetings.find((m) => m.id === params.meeting_id);
    if (params.kind !== "pre" || meeting?.brief_state !== "failed")
      return refuse({ code: -32602, message: "No scripted brief generation" });
    meeting.brief_state = "drafting";
    answer({ task_id: "stuck-brief", document_id: "stuck-brief" });
  }

  private recording(id: string): Recording | undefined {
    return [...this.records.values()].find((r) => r.id === id);
  }
}
