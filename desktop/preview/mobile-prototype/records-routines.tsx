import {
  section,
  detail,
  row,
  list,
  pill,
  success,
  tabs,
  label,
  intro,
  actions,
  btn,
  field,
  info,
  toggle,
} from "./parts";
const name = "Deals gone cold";
const words = "Draft a follow-up for deals with no reply in two weeks.";
const timing = row("repeat", "Every Monday", "9 am · New York", "rec-trigger");
const record = row("repeat", name, "Mondays at 9 am", "rec-runs");
const suggestion = row("mail", name, "Follow up after two weeks", "rec-suggest");
section("Routine ideas");
detail(
  "rec-templates",
  "New routine",
  "routines",
  <>
    {tabs(["Templates"], ["Describe it", "newroutine"])}
    {label("Suggested for you")}
    {suggestion}
    {label("Ideas that fit your apps")}
    {list(
      row("mail", "Inbox digest", "Gmail", "newroutine"),
      row("sales", "Pipeline review", "HubSpot", "newroutine"),
      row("cal", "Week ahead", "Google Calendar", "newroutine"),
    )}
    {label("More templates")}
    {row("people", "Meeting prep", "Calendar and Gmail", "newroutine")}
  </>,
);
detail(
  "rec-suggest",
  "Suggested routine",
  "routines",
  <>
    {intro(name, words)}
    {timing}
    {label("Why Atlas suggested this")}
    <div className="card">
      You checked for overdue replies twice last week.
      {row("chat", "Pipeline review", "Friday", "chat")}
      {row("chat", "Who needs a follow-up?", "Monday", "chat")}
    </div>
  </>,
  actions(btn("Change it first", "newroutine"), btn("Create", "rec-runs", true)),
);
detail(
  "rec-trigger",
  "When to run",
  "newroutine",
  <>
    {intro("Choose a trigger")}
    {list(
      row("clock", "On a schedule", "Mondays at 9 am", "newroutine"),
      row("bolt", "When something changes", "Watch a connected app", "rec-event"),
      row("eye", "Check a page", "Compare each visit", "rec-monitor"),
      row("link", "Custom webhook", "Receive events from another app", "rec-fields"),
    )}
    {label("End date")}
    {toggle("Stop on a date", false)}
  </>,
);
section("Routine triggers");
detail(
  "rec-event",
  "App changes",
  "rec-trigger",
  <>
    {field("When", "When Claire emails about pricing", 2)}
    {list(
      row("mail", "Gmail", "hannah@sales.example", "rec-manage"),
      row("people", "Claire Bennett", "claire@bennett.example", "person"),
    )}
    {field("Then", "Draft a reply with the latest quote.", 3)}
  </>,
  actions(btn("Create routine", "routines", true)),
);
detail(
  "rec-monitor",
  "Watch a page",
  "rec-trigger",
  <>
    {field("Page", "https://bennett.example/news")}
    {field("What to look for", "Tell me when Bennett announces a new office.", 3)}
    {timing}
    <div className="note">Quiet checks stay in run history.</div>
  </>,
  actions(btn("Create routine", "routines", true)),
);
detail(
  "rec-hook",
  "Webhook setup",
  "rec-trigger",
  <>
    {pill("Paused", "pause")}
    {intro("Verify a delivery", "Send a test event from your app before enabling this routine.")}
    {list(
      row("copy", "Callback address", "https://sales.example/events"),
      row("lock", "Signing secret", "Hidden"),
    )}
    {label("Test delivery")}
    {row("clock", "Waiting for an event", "Last checked just now", "rec-verified")}
  </>,
  actions(btn("Check again", "rec-verified", true)),
);
section("Routine controls");
detail(
  "rec-verified",
  "Webhook setup",
  "rec-hook",
  <>
    {success(
      "check",
      "Delivery verified",
      "The test event arrived at 9:40 am. Your routine is still paused.",
    )}
    {row("bolt", "New deal event", "Last delivery · Just now")}
  </>,
  actions(btn("Keep paused", "routines"), btn("Enable", "routines", true)),
);
detail(
  "rec-edit-routine",
  "Edit routine",
  "routine",
  <>
    {field("Name", name)}
    {field("What should Atlas do?", words, 4)}
    {label("Schedule")}
    {timing}
    {row("cal", "Ends October 30", "Change end date", "rec-trigger")}
    {row("trash", "Delete routine", null, "rec-delete")}
  </>,
  actions(btn("Cancel", "routine"), btn("Save changes", "rec-runs", true)),
);
detail(
  "rec-runs",
  "Run history",
  "routines",
  <>
    {intro(name, "On · Next Monday at 9 am")}
    {label("Monday, October 12")}
    <div className="card">
      {pill("Needs you")}
      <p>One open deal went quiet. I drafted a check-in for Ben.</p>
      {row("mail", "Review draft", null, "second")}
    </div>
    {label("October 5")}
    {row("check", "Nothing new", "9 am")}
    {label("September 28")}
    {row("alert", "Gmail disconnected", "9 am", "rec-connect-run")}
  </>,
  actions(btn("Edit", "rec-edit-routine"), btn("Run now", "rec-running", true)),
);
section("Routine lifecycle");
detail(
  "rec-paused",
  "Routine",
  "routine",
  <>
    {pill("Paused", "pause")}
    {intro(name, words)}
    {list(timing, record, row("trash", "Delete", null, "rec-delete"))}
  </>,
  actions(btn("Edit", "rec-edit-routine"), btn("Resume", "rec-runs", true)),
);
detail(
  "rec-delete",
  "Delete routine",
  "rec-paused",
  <>
    {intro("Delete this routine?", "Atlas will stop checking for quiet deals.")}
    {record}
  </>,
  actions(btn("Cancel", "rec-paused"), btn("Delete routine", "rec-deleted", true)),
);
detail(
  "rec-deleted",
  "Routines",
  "routines",
  <>
    <div className="card">
      <small>Deleting routine</small>
      <h3>{name}</h3>
      {actions(btn("Undo", "rec-paused", false, "undo"))}
    </div>
    {label("Still running")}
    {row("sun", "Morning brief", "Weekdays at 8 am", "routine")}
  </>,
);
section("Running a routine");
detail(
  "rec-running",
  "Run now",
  "rec-runs",
  <>
    {pill("Running", "repeat")}
    {intro(name, "Started at 9:40 am")}
    {list(
      row("check", "Read open deals", "HubSpot"),
      row("mail", "Looking for replies", "Gmail"),
      row("clock", "Draft follow-ups", "Waiting"),
    )}
  </>,
  actions(btn("View history", "rec-runs", true)),
);
detail(
  "rec-connect-run",
  "Run now",
  "rec-runs",
  <>
    {success(
      "mail",
      "Connect Gmail first",
      "Atlas needs to check recent replies before drafting follow-ups.",
    )}
    {record}
  </>,
  actions(btn("Cancel", "routines"), btn("Connect", "rec-consent-app", true)),
);
detail(
  "rec-ended",
  "Routine",
  "routines",
  <>
    {pill("Finished", "check")}
    {intro("Pilot check-ins", "Ended October 12 · Three runs")}
    {label("Last run")}
    {row("check", "No open pilot dates", "October 12 · 9 am")}
  </>,
  actions(btn("Delete", "rec-delete")),
);
section("Atlas’s own routines");
detail(
  "rec-builtins",
  "Atlas’s own",
  "routines",
  <>
    {label("Daily")}
    {list(toggle("Morning brief"), row("clock", "8:00 am", "New York", "rec-morning"))}
    {label("Meetings")}
    {list(
      toggle("Meeting prep"),
      row("cal", "Change when", "30 minutes before", "rec-pre"),
      toggle("Meeting write-ups"),
      row("doc", "Change what", "All meetings", "rec-post"),
    )}
  </>,
);
detail(
  "rec-pre",
  "Meeting prep",
  "rec-builtins",
  <>
    {label("Prepare a brief")}
    {list(
      ...[
        "15 minutes before",
        "30 minutes before",
        "An hour before",
        "The day before a first outside meeting",
      ].map((n, i) => row(i === 1 ? "check" : null, n, null, "rec-builtins")),
    )}
    {label("Include")}
    {toggle("Only outside meetings", true, "At least one person outside your company.")}
  </>,
);
detail(
  "rec-post",
  "Meeting write-ups",
  "rec-builtins",
  <>
    {intro("Which meetings?", "Atlas writes a summary when the transcript is ready.")}
    {list(
      row("check", "Every meeting", null, "rec-builtins"),
      row(null, "Only outside meetings", null, "rec-builtins"),
    )}
  </>,
);
section("Morning schedule");
detail(
  "rec-morning",
  "Morning brief",
  "rec-builtins",
  <>
    {toggle("Morning brief")}
    {field("Send at", "8:00 am")}
    {row("clock", "New York", "Time zone", "rec-zone")}
    {row("doc", "Read today’s brief", null, "brief")}
  </>,
  actions(btn("Save", "rec-builtins", true)),
);
detail(
  "rec-zone",
  "Morning brief",
  "rec-builtins",
  <>
    {intro("Which time zone?", "Atlas needs your time zone to schedule the brief.")}
    {info(["Send at", "8:00 am"])}
    {field("Time zone", "New York")}
  </>,
  actions(btn("Save", "rec-morning", true)),
);
detail(
  "rec-unsaved",
  "Morning brief",
  "rec-builtins",
  <>
    {pill("Couldn’t confirm", "alert", true)}
    {intro(
      "Check your schedule",
      "Atlas hasn’t answered yet. Check the saved time before making another change.",
    )}
    {row("clock", "Last known time", "8:00 am · New York")}
  </>,
  actions(btn("Try again", "rec-morning", true)),
);
