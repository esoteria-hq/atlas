import {
  section,
  detail,
  row,
  list,
  pill,
  tabs,
  label,
  intro,
  actions,
  btn,
  field,
  search,
  ask,
} from "./parts";
const today = row("sun", "Two renewals need you by noon", "Morning brief · Today", "brief");
const earlier = row("sun", "Three deals to revisit", "Monday, October 12", "rec-earlier");
const file = row("file", "Bennett pricing", "PDF · 2 pages", "rec-file");
const deck = row("layers", "Pipeline review", "Slides · 6 pages", "piece");
const report = row("repeat", "Quarterly pipeline", "Routine report · 9 am", "rec-report");
const mail = row("mail", "Sent pricing note to Claire", "Gmail · 9:41 am", "receipt");
section("Document library");
detail(
  "rec-docs",
  "Documents",
  "documents",
  <>
    {search("Find a document")}
    {label("Browse by kind")}
    {list(
      row("sun", "Morning briefs", null, "rec-daily"),
      row("cal", "Meetings", null, "rec-meetings"),
      row("repeat", "Routine reports", null, "rec-reports"),
      row("chat", "From your chats", null, "rec-chats"),
      row("spark", "From Atlas", null, "rec-atlas"),
    )}
    {label("Latest")}
    {list(today, report)}
  </>,
);
detail(
  "rec-daily",
  "Morning briefs",
  "rec-docs",
  <>
    {search("Find a brief")}
    {label("This week")}
    {list(today, earlier)}
    {label("Last week")}
    {row("sun", "Two quotes awaiting approval", "Friday, October 9", "rec-earlier")}
  </>,
);
detail(
  "rec-meetings",
  "Meetings",
  "rec-docs",
  <>
    {search("Find a meeting")}
    {label("Bennett renewal")}
    {list(
      row("doc", "Meeting brief", "Today · 9:10 am", "meeting"),
      row("doc", "Write-up", "Today · 11:08 am", "writeup"),
    )}
    {label("Pipeline review")}
    {row("cal", "Meeting prep", "Today · 1:30 pm", "piece")}
  </>,
);
section("Document origins");
detail(
  "rec-reports",
  "Routine reports",
  "rec-docs",
  <>
    {search("Find a report")}
    {label("Pipeline review")}
    {list(report, deck)}
    {label("Deals gone cold")}
    {row("mail", "One deal needs a follow-up", "October 12 · 9 am", "rec-runs")}
  </>,
);
detail(
  "rec-chats",
  "From your chats",
  "rec-docs",
  <>
    {search("Find a file")}
    {label("Bennett renewal prep")}
    {list(file, deck)}
    {label("Cash planning")}
    {row("grid", "Cash forecast", "13 weeks", "finance")}
  </>,
);
detail(
  "rec-atlas",
  "From Atlas",
  "rec-docs",
  <>
    {search("Find a document")}
    {label("Account news")}
    {list(
      row("globe", "Bennett expansion", "Today · 7:50 am", "rec-report"),
      row("doc", "New hiring plans", "Friday · 3 pm", "rec-report"),
    )}
  </>,
);
section("Reading a series");
detail(
  "rec-index",
  "Morning brief",
  "brief",
  <>
    {intro("Two renewals need you by noon", "Tuesday, October 13 · 8 am")}
    {actions(btn("Earlier", "rec-earlier", false, "chevl"), btn("Latest", "brief"))}
    {label("In this brief")}
    {list(
      row("flag", "First up", "Confirm Bennett’s seats", "brief"),
      row("cal", "Also today", "Pilot dates and pipeline review", "brief"),
      row("link", "Sources", "2 items", "rec-sources"),
    )}
    {row("repeat", "Open routine", null, "routine")}
  </>,
);
detail(
  "rec-earlier",
  "Morning brief",
  "rec-index",
  <>
    {intro("Three deals to revisit", "Monday, October 12 · 8 am")}
    {actions(btn("Earlier"), btn("Later", "brief", false, "chev"))}
    {label("First up")}
    <div className="card">
      <h3>Prepare for tomorrow</h3>
      <p>David has the annual quote. Ask him for a second option covering ten more seats.</p>
      {row("crm", "Bennett renewal", null, "deal")}
    </div>
    {row("link", "Sources", null, "rec-sources")}
  </>,
  ask("Ask about this brief"),
);
detail(
  "rec-sources",
  "Sources",
  "rec-index",
  <>
    {label("First up")}
    <div className="card">
      <small>Gmail · 8:42 am</small>
      <p>“Can you include both options in the email?”</p>
      {row("mail", "Bennett pricing", "Claire Bennett", "rec-source")}
    </div>
    {label("Also today")}
    {row("cal", "Pipeline review", "Google Calendar · 2 pm", "calendar")}
  </>,
);
section("Report and file reader");
detail(
  "rec-report",
  "Routine report",
  "rec-reports",
  <>
    {intro("Quarterly pipeline", "Pipeline review · Today at 9 am")}
    {label("Renewals")}
    <p>Bennett is the largest deal due this month. The board meets today.</p>
    {label("Pilots")}
    <p>Alvarez is waiting for two dates. A draft is ready to review.</p>
    {list(deck, row("link", "Sources", null, "rec-sources"))}
  </>,
  actions(btn("Open routine", "rec-runs", true)),
);
detail(
  "rec-file",
  "Bennett pricing",
  "documents",
  <>
    {pill("PDF · 1 of 2", "file")}
    <div className="card">
      <small>Annual quote · October 12</small>
      <h2>Bennett</h2>
      <p>Annual plan · 40 seats</p>
      <div className="rule spread">
        <b>Total</b>
        <b className="amount">$48,000</b>
      </div>
      <p>Pricing is valid through October 30.</p>
    </div>
    {row("chat", "Open the chat", "Bennett renewal prep", "chat")}
  </>,
  actions(btn("Download", null, false, "download"), btn("Save to Drive", "rec-drive", true)),
);
detail(
  "rec-drive",
  "Save to Drive",
  "rec-file",
  <>
    {intro("Choose a destination", "Connect a storage app to save this file.")}
    {file}
    {label("Connect")}
    {list(
      row("folder", "Google Drive", null, "rec-consent-app"),
      row("folder", "OneDrive", null, "connectors"),
    )}
  </>,
);
section("Activity filters");
detail(
  "rec-actions",
  "Activity",
  "activity",
  <>
    {tabs(
      ["Actions"],
      ["All", "activity"],
      ["Written", "rec-written"],
      ["Dismissed", "rec-dismissed"],
    )}
    {field("Find", "Bennett")}
    {label("Today")}
    {list(mail, row("cal", "Invited Claire", "9:30 am · Calendar", "invite"))}
    {row("clock", "Show earlier", null, "history")}
  </>,
);
detail(
  "rec-written",
  "Written for you",
  "activity",
  <>
    {search("Find a file")}
    {label("Today")}
    {list(deck, file)}
    {label("Yesterday")}
    {list(
      row("grid", "Cash forecast", "Live in Drive", "finance"),
      row("doc", "Renewal notes", "May be out of date", "rec-stale"),
      row("file", "Pilot dates", "Removed from Drive", "rec-gone"),
    )}
  </>,
);
detail(
  "rec-dismissed",
  "Dismissed",
  "activity",
  <>
    {label("Today")}
    <div className="card">
      <small>8:20 am · Sales</small>
      <h3>Check in with Ben</h3>
      <p>The pilot dates are still open.</p>
      {actions(btn("Restore", "needs", false, "undo"))}
    </div>
  </>,
);
section("What Atlas did");
detail(
  "rec-watch",
  "Activity",
  "activity",
  <>
    {intro("What Atlas is watching")}
    {list(
      row("mail", "Google", "Gmail and Calendar", "rec-manage"),
      row("repeat", "4 routines on", null, "routines"),
      row("slack", "Slack", "Interrupted", "slack"),
    )}
    {label("Today", "rec-behind", "Behind the scenes")}
    {list(mail, deck, today)}
    {row("search", "Find an action", null, "rec-actions")}
  </>,
);
detail(
  "rec-behind",
  "Behind the scenes",
  "rec-watch",
  <>
    {intro("Tuesday, October 13")}
    {label("People")}
    {row("people", "Updated 14 Rolodex pages", "9:30 am", "people")}
    {label("Routines")}
    {row("repeat", "Checked 3 quiet deals", "9 am", "rec-runs")}
    {label("Memory")}
    {row("book", "Learned 2 preferences", "8:42 am", "rec-recent")}
  </>,
);
detail(
  "rec-stale",
  "Renewal notes",
  "rec-written",
  <>
    {pill("May be out of date", "alert", true)}
    <p>This is the version Atlas made. Check Drive for recent edits.</p>
    <div className="card">
      <h3>Bennett renewal</h3>
      <p>Claire asked for an annual plan with 40 seats.</p>
    </div>
  </>,
  actions(btn("Download"), btn("Open in Drive", null, true, "out")),
);
section("File availability");
detail(
  "rec-gone",
  "Pilot dates",
  "rec-written",
  <>
    {pill("Removed from Drive", "alert", true)}
    <p>Showing the version Atlas made.</p>
    <div className="card">
      <h3>Alvarez pilot</h3>
      <p>Thursday, October 15 or Friday, October 16.</p>
    </div>
  </>,
  actions(btn("Download", null, true, "download")),
);
detail(
  "rec-file-missing",
  "File unavailable",
  "rec-written",
  <>
    {intro("I couldn’t find the file", "Open the original chat to see how Atlas made it.")}
    {row("chat", "Bennett renewal prep", null, "chat")}
  </>,
);
detail(
  "rec-drive-failed",
  "Save to Drive",
  "rec-file",
  <>
    {pill("Couldn’t save", "alert", true)}
    {intro("Check your connection", "You can download the PDF while Drive reconnects.")}
    {file}
  </>,
  actions(btn("Download"), btn("Try again", "rec-drive", true)),
);
