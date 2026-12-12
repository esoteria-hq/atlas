import type { AtlasOrbState } from "../../src/renderer/components/orb/atlas-orb.js";
import { Cue } from "./decision-controls";
import { Orb, VoidGround } from "./orb";
import {
  type Content,
  I,
  actions,
  ask,
  btn,
  detail,
  field,
  go,
  info,
  intro,
  label,
  list,
  page,
  pill,
  row,
  section,
  slot,
  tabs,
  updates,
  worth,
} from "./parts";

function moment(
  state: AtlasOrbState,
  status: string,
  text: string,
  note?: string,
  book?: "grow" | "save",
) {
  return (
    <div className="voiceStage">
      <Orb size={136} state={state} book={book ?? null} />
      {pill(status)}
      <h2>{text}</h2>
      {note && <p>{note}</p>}
    </div>
  );
}
function capsule(status: string, target: string) {
  return (
    <button className="capsule" onClick={() => go(target)}>
      <VoidGround.Provider value>
        <Orb size={26} />
      </VoidGround.Provider>
      {status}
      <I n="chev" />
    </button>
  );
}
function home(id: string, title: string, content: Content) {
  page(id, title, "home", content);
}
section("Arriving home");
home(
  "first-day",
  "First day",
  <>
    {moment(
      "idle",
      "Ready",
      "Tuesday 9:41 AM · Ready, Hannah",
      "What would you like to get off your plate?",
    )}
    {ask()}
    {label("Get started")}
    {list(
      row("mail", "Catch up on email", "Connect your inbox", "connectors"),
      row("cal", "Prepare for meetings", "Add a calendar", "connect"),
      row("repeat", "Plan my day", "Set up a morning brief", "newroutine"),
    )}
  </>,
);
home(
  "catch-up",
  "Catching up",
  <>
    {moment(
      "working",
      "2 of 3 apps",
      "Checking what changed",
      "You can ask a question while Atlas catches up.",
    )}
    {ask()}
    {label("Connected apps", "connectors", "Manage")}
    {list(
      row("mail", "Gmail", "42 messages checked", null, pill("Ready")),
      row("cal", "Calendar", "3 meetings today", null, pill("Ready")),
      row("slack", "Slack", "Reading #deals", null, pill("Syncing")),
    )}
  </>,
);
home(
  "quiet",
  "Clear morning",
  <>
    <div className="hero">
      <Orb size={72} />
      <h2>You’re caught up, Hannah</h2>
      <p>Your next meeting is in 49 minutes.</p>
    </div>
    {ask()}
    {label("Next up", "calendar", "Calendar")}
    {slot("10:30 am", "Bennett renewal", "30 min · Brief ready", "meeting")}
    {label("While you were away", "activity")}
    {list(
      row("doc", "Prepared your review", "6 slides · 9:12 am", "piece"),
      row("mail", "Found Claire’s reply", "Pricing options · 8:42 am", "person"),
    )}
    {label("This month", "value", "Details")}
    <div className="flex">
      {worth("$5,000")}
      {worth("$420", true)}
    </div>
  </>,
);
section("Following the money");
detail(
  "value",
  "This month",
  "home",
  <>
    {intro("Sources and estimates", "Estimates stay separate from confirmed outcomes.")}
    {label("Confirmed")}
    <div className="card">
      <div className="spread">
        {worth("$5,000")}
        {worth("$420", true)}
      </div>
      <div className="rule">
        {row("sales", "Expansion signed", "Bennett · 10 more seats", "grow")}
        {row("cut", "Unused seats removed", "Annual subscription", "save")}
      </div>
    </div>
    {label("Still open")}
    {list(
      row("crm", "Bennett renewal", "$48,000 · Negotiation", "deal"),
      row("doc", "Pricing options", "Waiting for your review", "review"),
    )}
  </>,
  ask("Ask about the figures"),
);
detail(
  "grow",
  "Grow",
  "value",
  <>
    {moment("alerting", "Confirmed", "$5,000", "Added to this year’s contract", "grow")}
    {label("Bennett expansion")}
    {list(
      row("crm", "10 additional seats", "$500 per seat · Signed Monday", "deal"),
      row("clip", "Signed order form", "Bennett · PDF", "documents"),
    )}
  </>,
  actions(btn("Open deal", "deal", true)),
);
detail(
  "save",
  "Save",
  "value",
  <>
    {moment("alerting", "Confirmed", "$420", "Removed from the next annual bill", "save")}
    {label("Subscription renewal")}
    {list(
      row("people", "7 unused seats", "$60 per seat · Removed Friday", "finance"),
      row("doc", "Revised invoice", "Annual plan · PDF", "documents"),
    )}
  </>,
  actions(btn("Open Finance", "finance", true)),
);
section("Speaking with Atlas");
detail(
  "voice-start",
  "Voice",
  "compose",
  <>
    {moment(
      "idle",
      "Microphone off",
      "Ask out loud",
      "Tap the microphone to start. You can review your words before sending.",
    )}
    {label("Try asking")}
    {list(
      row("cal", "What’s next on my calendar?", null, "thinking"),
      row("mail", "Read Claire’s last email", null, "speaking"),
    )}
  </>,
  actions(btn("Type", "compose"), btn("Speak", "voice", true, "mic")),
);
detail(
  "thinking",
  "Thinking",
  "voice",
  <>
    {moment("thinking", "Microphone off", "What changed before my next meeting?")}
    <div className="card">
      {row("cal", "Bennett renewal", "10:30 am · Google Calendar", "meeting")}
      <div className="rule">
        <small className="flex">
          <I n="reload" />
          Checking Claire’s latest replies
        </small>
      </div>
    </div>
  </>,
  actions(btn("Stop", "compose"), btn("Open chat", "speaking", true)),
);
detail(
  "speaking",
  "Speaking",
  "thinking",
  <>
    {moment(
      "speaking",
      "Reading aloud",
      "Claire confirmed 40 seats. She still needs both pricing options for the board.",
    )}
    {label("Source")}
    {row("mail", "Re: Pricing for today", "Claire Bennett · 8:42 am", "person")}
    {capsule("Pause answer", "muted")}
  </>,
  actions(btn("Close", "home"), btn("Review draft", "review", true)),
);
section("Voice controls");
detail(
  "muted",
  "Muted",
  "speaking",
  <>
    {moment("muted", "Muted", "Reading paused", "Claire confirmed 40 seats.")}
    <div className="note">She still needs both pricing options for the board.</div>
    {label("Continue in text")}
    {row("chat", "Bennett renewal", "Read the answer in chat", "chat")}
  </>,
  actions(btn("End", "home"), btn("Resume", "speaking", true, "play")),
);
detail(
  "voice-retry",
  "Try again",
  "voice",
  <>
    {moment(
      "held",
      "Audio interrupted",
      "I missed the last few words",
      "Review what I heard or record it again.",
    )}
    {field("Your words", "What changed before my", 3)}
  </>,
  actions(btn("Record again", "voice"), btn("Edit text", "spoken", true)),
);
detail(
  "voice-blocked",
  "Microphone access",
  "voice-start",
  <>
    {moment(
      "muted",
      "Microphone off",
      "Atlas can’t hear you",
      "Allow microphone access in your phone settings to talk to Atlas.",
    )}
    {list(row("mic", "Microphone", "Access denied", "permissions", pill("Off")))}
  </>,
  actions(btn("Use text", "compose"), btn("Permissions", "permissions", true)),
);
section("Quiet hours and alerts");
home(
  "overnight",
  "Overnight",
  <>
    {moment(
      "overnight",
      "Quiet until 8:00 am",
      "Working overnight",
      "I’ll have your morning brief ready at 8.",
    )}
    {ask()}
    {label("Scheduled", "routines", "Routines")}
    {slot("7:30 am", "Review renewals", "Watch for replies from customers", "routine")}
    {row("moon", "Quiet hours", "6:00 pm to 8:00 am", "brings")}
  </>,
);
home(
  "wake",
  "Needs attention",
  <>
    {moment(
      "alerting",
      "Due in 30 minutes",
      "Claire is waiting for pricing",
      "Your email is ready. Nothing has been sent.",
    )}
    <div className="card">
      {row("mail", "Pricing for today’s review", "To Claire Bennett", "review")}
      {actions(btn("Later", "later"), btn("Review", "review", true))}
    </div>
    {label("Up next", "calendar", "Calendar")}
    {slot("10:30 am", "Bennett renewal", "30 min · Brief ready", "meeting")}
  </>,
);
home(
  "background",
  "In progress",
  <>
    <Cue text="Researching 34 accounts" target="running" />
    {intro("Tuesday 9:41 AM · Ready, Hannah", "I’m checking the last 6 accounts.")}
    {ask()}
    {updates}
    {label("Up next", "calendar", "Calendar")}
    {slot("10:30 am", "Bennett renewal", "30 min · Brief ready", "meeting")}
  </>,
);
section("Meeting notices");
detail(
  "offer",
  "Meeting starting",
  "home",
  <>
    {moment("alerting", "Starts now", "Bennett renewal", "10:30 to 11:00 am · Google Meet")}
    {list(
      row("people", "Claire Bennett and you", null, "meeting"),
      row("doc", "Review the brief", "Pricing and seat count", "meeting"),
    )}
    <p>Ask everyone before recording audio.</p>
  </>,
  actions(btn("Skip", "home"), btn("Set up notes", "rec-consent", true)),
);
detail(
  "live",
  "Taking notes",
  "meeting",
  <>
    {moment(
      "recording",
      "Recording · 18:42",
      "Bennett renewal",
      "You can leave this screen while Atlas takes notes.",
    )}
    {capsule("Return to recording", "capsule-record")}
    {label("Latest transcript")}
    {row(
      "wave",
      "Claire Bennett",
      "We can confirm forty seats today. The board needs both options by Friday.",
      "transcript",
    )}
  </>,
  actions(btn("Pause", "capsule-paused"), btn("Stop", "rec-processing", true, "stop")),
);
detail(
  "check-in",
  "Still meeting?",
  "live",
  <>
    {moment(
      "held",
      "Recording · 32:04",
      "The scheduled time is up",
      "Stop now for a write-up or keep taking notes if the call is running over.",
    )}
    {list(row("cal", "Bennett renewal", "Scheduled to end at 11:00 am", "meeting"))}
  </>,
  actions(btn("Keep recording", "live"), btn("Stop", "rec-processing", true)),
);
section("After a decision");
detail(
  "grace",
  "Undo available",
  "review",
  <>
    {moment("undo", "Queued", "Sending in 5 seconds", "Pricing for today’s review")}
    <div className="card">
      {info(["To", "Claire Bennett"], ["From", "hannah@sales.example"])}
      <progress value={5} max={5} aria-label="Time remaining" />
    </div>
  </>,
  actions(btn("Undo send", "review", true, "undo")),
);
detail(
  "verifying",
  "Verifying",
  "activity",
  <>
    {moment(
      "verifying",
      "Checking Gmail",
      "Did your email go through?",
      "I’ll check the Sent folder before taking another step.",
    )}
    {list(row("mail", "Pricing for today’s review", "Claire Bennett · 9:41 am", "delivery"))}
  </>,
  actions(btn("Back to activity", "activity", true)),
);
detail(
  "confirmed",
  "Delivery confirmed",
  "activity",
  <>
    {moment("done", "Sent", "Your message is in Sent", "Confirmed by Gmail at 9:41 am.")}
    {list(row("mail", "Pricing for today’s review", "Claire Bennett", "receipt"))}
  </>,
  actions(btn("Done", "home"), btn("See receipt", "receipt", true)),
);
section("Spoken decisions");
detail(
  "which",
  "Which one?",
  "voice",
  <>
    {intro("Which draft did you mean?", "You said “Send the email.” Two drafts are waiting.")}
    {label("Choose a draft")}
    {list(
      row("mail", "Pricing for today’s review", "Claire Bennett", "review"),
      row("mail", "Pilot dates", "Ben Alvarez", "second"),
    )}
  </>,
  ask("Say which draft", "voice"),
);
detail(
  "refused",
  "Review required",
  "voice",
  <>
    {moment(
      "held",
      "Nothing sent",
      "Check the attachment first",
      "Claire will receive your pricing sheet. Review the file and recipient before sending.",
    )}
    {list(row("file", "Price options.pdf", "2 pages · 84 KB", "files-review"))}
  </>,
  actions(btn("Later", "later"), btn("Open draft", "files-review", true)),
);
detail(
  "answer-voice",
  "Two questions",
  "voice",
  <>
    {tabs(["1 · Region"], ["2 · Timing", "question-time"])}
    {intro("Where should I look?", "I heard “Northeast only.”")}
    {list(
      row("check", "Northeast only", "18 accounts"),
      row("globe", "Both regions", "34 accounts", "question"),
    )}
    {label("Your answer")}
    {field("Region", "Northeast only")}
  </>,
  actions(btn("Speak again", "voice"), btn("Next", "question-time", true)),
);
