import {
  section,
  detail,
  row,
  list,
  tabs,
  label,
  intro,
  actions,
  btn,
  field,
  pill,
  person,
  success,
} from "./parts";
section("Webhook deliveries");
detail(
  "rec-fields",
  "Webhook setup",
  "rec-trigger",
  <>
    {intro("Event fields", "Describe the fields your app sends to Atlas.")}
    {field("Field name", "deal")}
    {tabs(["Text"], ["Number"], ["Yes or no"])}
    {row("minus", "Remove field")}
    {row("plus", "Add event field")}
    <div className="note">
      Atlas accepts signed deliveries only. Verify a test delivery before you turn this on.
    </div>
  </>,
  actions(btn("Create signed webhook", "rec-secret", true)),
);
detail(
  "rec-secret",
  "Signing secret",
  "rec-fields",
  <>
    {intro("Copy the secret now", "You’ll only see this secret during setup.")}
    {list(
      row("copy", "Callback address", "https://sales.example/events"),
      row("lock", "Signing secret", "••••••••••••••••"),
    )}
    {actions(btn("Show secret"), btn("Copy"))}
  </>,
  actions(btn("Continue", "rec-hook", true)),
);
detail(
  "rec-rotate",
  "Webhook setup",
  "rec-hook",
  <>
    {pill("Waiting for verification", "clock")}
    {intro(
      "No valid delivery yet",
      "Check the callback address and make sure your app signed the event.",
    )}
    {label("Expected fields")}
    {row("doc", "deal", "Text · Required")}
    {row("reload", "Rotate signing secret", null, "rec-secret")}
  </>,
  actions(btn("Check delivery", "rec-verified", true)),
);
section("Calendar exceptions");
detail(
  "rec-partial-calendar",
  "Calendar",
  "calendar",
  <>
    {pill("Partial results", "alert", true)}
    {intro("Tuesday, October 13", "Outlook didn’t respond. These events are from Google Calendar.")}
    {label("All day")}
    {row("cal", "Planning day", "Sales team")}
    {label("In progress")}
    {row("camera", "Bennett renewal", "Until 11 am", "meeting")}
  </>,
  actions(btn("Try again", "calendar", true)),
);
detail(
  "rec-no-time",
  "Find time",
  "find",
  <>
    {intro("No shared openings", "Try another week or a shorter meeting.")}
    {person}
    {label("Duration")}
    {tabs(["1 hour"], ["45 min", "find"], ["30 min", "find"])}
    {label("Week of October 12")}
    {row("cal", "Next week", "October 19 to 25", "find")}
  </>,
  actions(btn("Offer your times", "rec-availability", true)),
);
detail(
  "rec-no-calendar",
  "Calendar",
  "calendar",
  <>
    {success("cal", "Connect a calendar", "See upcoming meetings and find times to meet.")}
    {row("mic", "Record without an invite", null, "rec-unscheduled")}
  </>,
  actions(btn("Connect calendar", "rec-apps", true)),
);
section("Recording exceptions");
detail(
  "rec-gaps",
  "Transcript",
  "meeting",
  <>
    {pill("Partial audio", "alert", true)}
    {intro(
      "Recording gaps",
      "The audio device changed. About 45 seconds of the conversation are missing.",
    )}
    {label("11:50 · Claire Bennett")}
    <p>We’re at forty right now.</p>
    <div className="note">Audio unavailable · 11:52 to 12:37</div>
    {label("12:38 · David Park")}
    <p>The board will see both options.</p>
  </>,
  actions(btn("Open recording", "rec-audio", true)),
);
detail(
  "rec-mic",
  "Transcript",
  "meeting",
  <>
    {pill("One side only", "alert", true)}
    {intro(
      "Your voice is missing",
      "The recorder didn’t capture your microphone. Review the other speakers below.",
    )}
    {label("11:50 · Claire Bennett")}
    <p>Could we add ten more in January?</p>
    {label("12:18 · David Park")}
    <p>We can stay on annual billing.</p>
  </>,
  actions(btn("Recording details", "rec-audio", true)),
);
detail(
  "rec-ended-call",
  "Recording",
  "meeting",
  <>
    {success(
      "clock",
      "Recording stopped",
      "The scheduled meeting ended at 11 am. Anything said after that time is missing.",
    )}
    {row("wave", "Open transcript", "30 minutes captured", "transcript")}
  </>,
  actions(btn("Record another meeting", "rec-unscheduled", true)),
);
section("Write-up exceptions");
for (const [id, title, note, cta, target] of [
  [
    "unchecked",
    "Check the summary",
    "Atlas couldn’t compare these notes with the transcript.",
    "Review transcript",
    "transcript",
  ],
  [
    "short",
    "Partial write-up",
    "The summary covers only the first part of the call.",
    "Read the rest",
    "transcript",
  ],
  [
    "failed",
    "Write-up failed",
    "The audio is available. Atlas couldn’t finish the write-up.",
    "Try again",
    "rec-processing",
  ],
] as const)
  detail(
    "rec-" + id,
    "Write-up",
    "meeting",
    <>
      {pill(title, "alert", true)}
      {intro("Bennett renewal", note)}
      {list(
        row("wave", "Transcript", "24 minutes", "transcript"),
        row("mic", "Recording details", null, "rec-audio"),
      )}
    </>,
    actions(btn(cta, target, true)),
  );
section("Commitment progress");
for (const [id, state, explanation, cta, next] of [
  ["filed", "In progress", "Atlas is preparing both quotes for Claire.", "View task", "task"],
  [
    "awaiting",
    "Needs you",
    "Both options are ready. Check the email before sending.",
    "Review draft",
    "review",
  ],
  [
    "sent",
    "Done",
    "Atlas emailed Claire both quotes before the board meeting.",
    "View receipt",
    "receipt",
  ],
] as const)
  detail(
    "rec-" + id,
    "Commitment",
    "writeup",
    <>
      {pill(state)}
      {intro("Send both quotes", explanation)}
      {person}
      {label("From the meeting")}
      {row("wave", "Hannah’s promise", "12:01 · Bennett renewal", "transcript")}
    </>,
    actions(btn(cta, next, true)),
  );
