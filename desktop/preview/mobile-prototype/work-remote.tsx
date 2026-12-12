import { Orb } from "./orb";
import {
  section,
  detail,
  row,
  list,
  tabs,
  btn,
  actions,
  pill,
  ask,
  intro,
  label,
  field,
  success,
  tile,
  info,
  key,
  search,
  person,
} from "./parts";
section("File library");
detail(
  "job-files",
  "Files",
  "documents",
  <>
    {search("Search files")}
    {label("From your chat")}
    {list(
      row("doc", "Bennett renewal", "Document", "job-document"),
      row("file", "Bennett quote.pdf", "PDF · 210 KB", "job-pdf"),
      row("grid", "Q4 sales plan", "Spreadsheet", "job-sheet"),
      row("wave", "Meeting memo", "Audio · 0:48", "job-audio"),
    )}
    {label("Earlier")}
    {list(
      row("play", "Pilot walkthrough", "Video · 2:10", "job-video"),
      row("term", "Forecast", "Code", "job-code"),
      row("dashboard", "Seat planner", "Canvas", "job-canvas"),
      row("folder", "October files", "Archive", "job-unavailable"),
    )}
  </>,
  ask("Ask about a file"),
);
const quote = (
  <div className="card">
    <small>BENNETT · OCTOBER</small>
    <h2>Renewal quote</h2>
    <p>Annual plan for the operations team</p>
    <div className="rule">{info(["Seats", "40"], ["Term", "12 months"])}</div>
    <div className="rule">
      <small>Annual total</small>
      <div className="metric">$48,000</div>
    </div>
  </div>
);
detail(
  "job-pdf",
  "Bennett quote.pdf",
  "job-files",
  <>
    {quote}
    <div className="spread">
      {key("minus", "job-pdf", "Zoom out")}
      <small>Page 1 of 2 · Fit width</small>
      {key("plus", "job-zoom", "Zoom in")}
    </div>
    {label("Related")}
    {person}
  </>,
  ask("Ask about this PDF"),
  key("upload", "job-share"),
);
detail(
  "job-zoom",
  "Page 1 of 2",
  "job-pdf",
  <>
    <div style={{ overflow: "auto" }}>
      <div style={{ width: "150%", fontSize: "1.3em" }}>{quote}</div>
    </div>
    <div className="spread">
      {key("minus", "job-pdf", "Zoom out")}
      <small>150% · Drag to pan</small>
      {key("collapse", "job-pdf", "Fit width")}
    </div>
  </>,
  actions(btn("Fit width", "job-pdf", true)),
);
section("File previews");
detail(
  "job-document",
  "Bennett renewal",
  "job-files",
  <>
    {tabs(["Document"], ["Sources", "job-hits"])}
    {intro("Renewal brief", "Prepared for Hannah Kowalski · 9:12 am")}
    <p>Claire confirmed 40 seats for the operations team. The previous quote included 50.</p>
    <div className="note">“What will my team need to do in the first week?”</div>
    {label("Before the call")}
    {list(
      row("file", "Check the revised quote", "40 seats · $48,000", "job-pdf"),
      row("cal", "Review the agenda", "10:30 am", "meeting"),
    )}
  </>,
  ask("Say what to change"),
  key("upload", "job-share"),
);
detail(
  "job-sheet",
  "Q4 sales plan",
  "job-files",
  <>
    {tabs(["Accounts"], ["Forecast", "finance"])}
    {label("34 rows · 6 open deals")}
    <div className="card">
      <small>Account · Stage · Value</small>
      {list(
        row(null, "Bennett", "Negotiation", "deal", <b className="amount">$48,000</b>),
        row(null, "Alvarez", "Pilot", "job-quiet", <b className="amount">$18,000</b>),
      )}
    </div>
    {label("B2 · Selected cell")}
    {field("Stage", "Negotiation")}
    {person}
  </>,
  ask("Ask about this sheet"),
);
detail(
  "job-canvas",
  "Seat planner",
  "job-files",
  <>
    {pill("Canvas", "dashboard")}
    {intro("Annual estimate", "Bennett renewal")}
    <div className="card">
      <small>Number of seats</small>
      <div className="spread">
        {key("minus", "job-canvas", "Remove seat")}
        <div className="metric">40</div>
        {key("plus", "job-canvas", "Add seat")}
      </div>
      <div className="rule">
        <small>Annual total</small>
        <div className="metric">$48,000</div>
      </div>
    </div>
    {label("Compare")}
    {row("file", "Renewal quote", "40 seats", "job-pdf")}
  </>,
  ask("Say what to change"),
  key("upload", "job-share"),
);
section("More file types");
detail(
  "job-code",
  "Forecast.ts",
  "job-files",
  <>
    {tabs(["Code"], ["Preview", "job-canvas"])}
    {label("TypeScript · 5 lines")}
    <div className="card">
      <pre style={{ fontSize: 13, overflow: "auto", lineHeight: 2 }}>
        {
          "1  const seats = 40;\n2  const annual = 1200;\n3  export function total() {\n4    return seats * annual;\n5  }"
        }
      </pre>
    </div>
    {label("Output")}
    {row("dashboard", "Seat planner", "Canvas", "job-canvas")}
  </>,
  ask("Ask about this code"),
  key("copy", "job-code"),
);
detail(
  "job-video",
  "Pilot walkthrough",
  "job-files",
  <>
    <div className="art">
      <span>01</span>
      <strong>
        First week
        <br />
        guide
      </strong>
      <span>OPERATIONS</span>
    </div>
    <progress aria-label="Playback" value={32} max={130} />
    <div className="spread">
      {key("play", "job-video", "Play video")}
      <small>0:32 / 2:10</small>
      {key("expand", "job-video", "Full screen")}
    </div>
    {label("From your chat")}
    {row("chat", "Bennett onboarding", "Yesterday", "chat")}
  </>,
  ask("Ask about this video"),
);
detail(
  "job-sealed",
  "Page preview",
  "job-files",
  <>
    {pill("HTML", "browser")}
    {intro("October issue", "Preview of a saved page")}
    <div className="card">
      <small>FIELD NOTES · 04</small>
      <h2>What buyers ask before they sign</h2>
      <p>We went back through 34 conversations with operations leads.</p>
      {actions(btn("Read issue", "site", true))}
    </div>
  </>,
  ask("Ask about this page"),
);
section("File recovery");
detail(
  "job-opening",
  "Picture",
  "job-files",
  <>
    <div className="hero">
      <Orb size={70} state="working" />
      <h2>Opening the picture</h2>
      <p>October announcement · 1.2 MB</p>
    </div>
  </>,
  actions(btn("Cancel", "job-files")),
);
detail(
  "job-unavailable",
  "October files",
  "job-files",
  <>
    {success("folder", "No preview available", "Download this archive to open it on your phone.")}
    {row("file", "October.zip", "Archive · 6.4 MB")}
  </>,
  actions(btn("Download", "job-files", true, "download")),
);
detail(
  "job-space",
  "File space",
  "make",
  <>
    {pill("Nearly full", "alert", true)}
    {intro("Manage files", "Delete files you no longer need to make room for new work.")}
    {label("Recent files")}
    {list(
      row("eye", "October announcement", "Picture · 1.2 MB", "job-delete"),
      row("layers", "Pipeline review", "Deck · 2.4 MB", "piece"),
    )}
  </>,
  actions(btn("View all files", "job-files", true)),
);
section("Share with people");
detail(
  "job-named",
  "Share with people",
  "job-share",
  <>
    {intro("Pipeline review", "Version 3 · 6 slides")}
    {field("Email addresses", "claire@bennett.example")}
    {label("People")}
    {person}
  </>,
  actions(btn("Cancel", "job-share"), btn("Share", "job-shared", true)),
);
detail(
  "job-shared",
  "Sharing",
  "job-share",
  <>
    {success("check", "Link copied", "Pipeline review was shared with Claire Bennett.")}
    {label("Who has access")}
    {person}
  </>,
  actions(btn("Revoke", "job-revoke"), btn("Done", "piece", true)),
);
detail(
  "job-unreachable",
  "Share",
  "piece",
  <>
    {success(
      "download",
      "Download instead",
      "The sharing service can’t be reached. Download a copy to share from your phone.",
    )}
    {row("layers", "Pipeline review.pptx", "Version 3 · 2.4 MB", "piece")}
  </>,
  actions(btn("Download", "job-download", true)),
);
section("Cloud computer states");
const screen = (
  <div className="card">
    <small>Cloud computer · Browser</small>
    <h3>October invoices</h3>
    {list(
      row("file", "Invoice 1048", "Bennett", "job-reminder"),
      row("file", "Invoice 1052", "Alvarez", "job-invoices"),
    )}
  </div>
);
detail(
  "job-cloud",
  "Cloud computer",
  "chat",
  <>
    {pill("Awake", "sun")}
    {intro("Atlas is working", "Checking overdue invoices.")}
    {screen}
    {label("Controls")}
    {list(
      row("browser", "Atlas’s browser", "View page", "job-browser"),
      row("play", "Teach a task", "Record a demonstration", "job-teach"),
    )}
  </>,
  actions(btn("Open chat", "chat"), btn("Take over", "handoff", true)),
);
detail(
  "job-sleep",
  "Cloud computer",
  "chat",
  <>
    {success("moon", "Sleeping", "Open the computer to start a new session.")}
    {row("computer", "Where Atlas runs", "Cloud computer", "where")}
  </>,
  actions(btn("Open computer", "job-wake", true)),
);
detail(
  "job-wake",
  "Cloud computer",
  "job-sleep",
  <>
    <div className="hero">
      <Orb size={78} state="working" />
      <h2>Waking up…</h2>
      <p>Atlas will continue when the computer is ready.</p>
    </div>
    {row("chat", "Check overdue invoices", "Waiting for the computer", "chat")}
  </>,
  actions(btn("Open chat", "chat"), btn("Check again", "job-cloud", true)),
);
section("Computer access");
for (const [id, title, note] of [
  ["hours", "Out of hours", "Your cloud computer has used its available hours."],
  ["unavailable-pc", "Can’t be used", "The cloud computer isn’t available right now."],
  ["busy", "Waiting for a turn", "Another task is using this computer."],
] as const) {
  detail(
    "job-" + id,
    "Cloud computer",
    "job-cloud",
    <>
      {success("computer", title, note)}
      {label("Waiting task")}
      {row("file", "Check overdue invoices", "Finance", "job-invoices")}
    </>,
    actions(
      btn("Open chat", "chat"),
      id === "hours" ? btn("View plan", "billing", true) : btn("Check again", "job-wake", true),
    ),
  );
}
section("Take over");
for (const [id, title, note] of [
  ["signin", "Atlas needs you to sign in", "Sign in to QuickBooks on the cloud computer."],
  ["verify", "Verify it’s you", "Complete the verification on the cloud computer."],
  ["manual", "Check this step", "Review the selected invoices on the cloud computer."],
] as const) {
  detail(
    "job-" + id,
    "Cloud computer",
    "job-cloud",
    <>
      {pill("Waiting for you", "hand")}
      {intro(title, note)}
      {screen}
      {label("When you’re done")}
      <p>Hand back control so Atlas can continue.</p>
    </>,
    actions(btn("Open chat", "chat"), btn("Take over", "handoff", true)),
  );
}
section("Browser access");
detail(
  "job-browser",
  "Atlas’s browser",
  "job-cloud",
  <>
    {pill("Watching", "eye")}
    {intro("Atlas is browsing", "Take over to click or type on the page.")}
    {screen}
    {label("On your Mac")}
    {row("out", "Open in a window", "For dropdowns, autofill or file pickers", "job-window")}
  </>,
  actions(btn("Take over", "handoff", true)),
);
detail(
  "job-window",
  "Atlas’s browser",
  "job-browser",
  <>
    {success(
      "browser",
      "Open on your Mac",
      "Atlas keeps working in its browser. Take over before you click or type.",
    )}
    {row("computer", "Connected Mac", "Where Atlas runs", "devices")}
  </>,
  actions(btn("Take over", "handoff", true)),
);
detail(
  "job-closed",
  "Atlas’s browser",
  "job-cloud",
  <>
    {success("browser", "Browser closed", "It opens again when Atlas browses.")}
    {row("computer", "No browser on this computer", "Choose where Atlas runs", "where")}
  </>,
  actions(btn("Return to chat", "chat", true)),
);
section("Teach a task");
detail(
  "job-teach",
  "Teach a task",
  "job-cloud",
  <>
    {tile("play")}
    {intro(
      "Show Atlas what to do",
      "Record yourself completing the task on the cloud computer. Atlas will learn from the recording in this chat.",
    )}
    {list(
      row("computer", "Cloud computer", "Awake", "job-cloud"),
      row("clock", "Up to 10 minutes", "Stop when you’re done"),
    )}
  </>,
  actions(btn("Cancel", "chat"), btn("Record", "job-recording", true)),
);
detail(
  "job-recording",
  "Teach a task",
  "job-teach",
  <>
    {pill("Recording · 8:42", "wave")}
    {intro("You’re in control", "Show Atlas how to check overdue invoices.")}
    {screen}
  </>,
  actions(btn("Discard", "job-discard"), btn("Stop", "job-captured", true, "stop")),
);
detail(
  "job-lastminute",
  "Teach a task",
  "job-recording",
  <>
    {pill("Recording · 0:46", "clock")}
    {intro("Less than a minute left", "Finish the last step, then stop recording.")}
    {screen}
  </>,
  actions(btn("Discard", "job-discard"), btn("Stop", "job-captured", true, "stop")),
);
section("Recording outcomes");
detail(
  "job-captured",
  "Teach a task",
  "job-cloud",
  <>
    {success("check", "Recording ended", "Atlas learns from it once it’s free.")}
    {row("chat", "Check overdue invoices", "Cloud computer · 1:18", "chat")}
  </>,
  actions(btn("Discard", "job-discard"), btn("Open chat", "chat", true)),
);
detail(
  "job-discard",
  "Teach a task",
  "job-recording",
  <>
    {tile("trash")}
    {intro(
      "Discard recording?",
      "Atlas won’t learn from this demonstration. You can record it again.",
    )}
    {row("computer", "Check overdue invoices", "Cloud computer · 1:18")}
  </>,
  actions(btn("Keep", "job-recording"), btn("Discard", "job-teach", true)),
);
detail(
  "job-teacherror",
  "Teach a task",
  "job-teach",
  <>
    {success("alert", "Recording couldn’t load", "Check your connection and try again.")}
    {row("computer", "Cloud computer", "Check connection", "job-cloud")}
  </>,
  actions(btn("Discard", "job-discard"), btn("Try again", "job-captured", true)),
);
