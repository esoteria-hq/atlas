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
  renewal,
  key,
  search,
  person,
} from "./parts";
const title = "Q4 territory research";
const plan = row("grid", "Q4 sales plan", "Spreadsheet · 34 rows", "job-sheet");
const work = row("list", title, "2 of 4 steps · Waiting for you", "task");
const question = "Which accounts should I focus on next quarter?";
section("Chat options");
detail(
  "job-chatmenu",
  "Chat options",
  "chat",
  <>
    {intro(title, "Today at 9:22 am")}
    {list(
      row("list", "Task details", "2 of 4 steps", "job-task"),
      row("folder", "Work area", "Sales", "job-area"),
      row("grid", "App views", "Sales tools", "view-card"),
      row("pen", "Rename chat", null, "job-rename"),
      row("search", "Search in chat", null, "job-find"),
    )}
    {label("More")}
    {list(
      row("repeat", "Make a routine", null, "newroutine"),
      row("computer", "Cloud computer", null, "job-cloud"),
      row("play", "Teach a task", null, "job-teach"),
      row("trash", "Delete chat", null, "job-deletechat"),
    )}
  </>,
);
detail(
  "job-rename",
  "Rename chat",
  "job-chatmenu",
  <>
    {field("Chat name", "Q4 accounts by region")}
    {label("First message")}
    <div className="bubble mine">{question}</div>
  </>,
  actions(btn("Cancel", "job-chatmenu"), btn("Save", "chats", true)),
);
detail(
  "job-area",
  "Work area",
  "job-chatmenu",
  <>
    {intro("Move chat", title)}
    {list(
      row("sales", "Sales", null, "chat", pill("Current", "check")),
      row("marketing", "Marketing", null, "marketing"),
      row("finance", "Finance", null, "finance"),
      row("ops", "Operations", null, "ops"),
      row("pen", "Make", null, "make"),
      row("minus", "No area", null, "chats"),
    )}
  </>,
);
section("Chat history");
detail(
  "job-deletechat",
  "Delete chat",
  "job-chatmenu",
  <>
    {tile("trash")}
    {intro("Delete this chat?", "You can’t undo this.")}
    {work}
    {label("First message")}
    <div className="bubble mine">{question}</div>
  </>,
  actions(btn("Keep", "chat"), btn("Delete", "job-nochat", true)),
);
detail(
  "job-nochat",
  "Chats",
  "home",
  <>
    {search("Search chats")}
    {success(
      "chat",
      "Start a chat",
      "Ask a question or give Atlas a task. Your conversations will appear here.",
    )}
    {list(
      row("cal", "Prep for my next meeting", null, "meeting"),
      row("inbox", "Check unread mail", null, "compose"),
    )}
  </>,
  ask(),
);
detail(
  "job-find",
  "Search in chat",
  "chat",
  <>
    {search("region")}
    {label("2 matches")}
    <div className="card">
      <small>Atlas · 9:24 am</small>
      <h3>Which region should I use?</h3>
      <p>The plan covers the Northeast.</p>
      {actions(btn("Show in chat", "chat", true))}
    </div>
    {row("chat", "Use both regions.", "You · 9:26 am", "result")}
  </>,
);
section("Search across Atlas");
detail(
  "job-search",
  "Search or ask",
  "home",
  <>
    {search()}
    {label("Recent")}
    {list(row("clock", "Bennett", null, "search"), row("clock", "Q4 territory", null, "job-find"))}
    {label("Jump to")}
    {list(
      row("people", "Rolodex", null, "people"),
      row("list", "Tasks", null, "job-underway"),
      row("folder", "Files", null, "job-files"),
      row("gear", "Settings", null, "settings"),
    )}
  </>,
  ask(),
);
detail(
  "job-hits",
  "Results",
  "job-search",
  <>
    {search("Bennett")}
    {tabs(["All"], ["People", "people"], ["Files", "job-files"], ["Chats", "job-find"])}
    {label("People and deals")}
    {list(person, renewal)}
    {label("Files")}
    {list(
      row("doc", "Bennett renewal brief", "Yesterday", "job-document"),
      row("file", "Bennett quote", "PDF · 2 pages", "job-pdf"),
    )}
    {label("In chats")}
    {work}
  </>,
  ask("Ask about Bennett"),
);
detail(
  "job-nohits",
  "Search",
  "job-search",
  <>
    {search("Bennett archive")}
    {success(
      "search",
      "No matches",
      "Try a shorter name or ask Atlas to look through your connected apps.",
    )}
    {actions(btn("Clear search", "job-search"))}
  </>,
  ask("Ask about Bennett archive"),
);
section("Chat messages");
detail(
  "job-message",
  "Your message",
  "chat",
  <>
    <div className="bubble mine">{question}</div>
    {label("Message actions")}
    {list(
      row("pen", "Edit message", null, "job-edit"),
      row("copy", "Copy text", null, "chat"),
      row("repeat", "Ask again", null, "running"),
    )}
  </>,
);
detail(
  "job-edit",
  "Edit message",
  "chat",
  <>
    {field("Message", question + " Use both regions.", 5)}
    {label("Attached")}
    {plan}
  </>,
  actions(btn("Cancel", "chat"), btn("Send", "running", true)),
);
detail(
  "job-answer",
  "Answer options",
  "result",
  <>
    <div className="flex">
      <Orb size={32} />
      <b>Atlas</b>
    </div>
    <p className="answer">Start with Bennett and Alvarez. Neither has a follow-up scheduled.</p>
    {list(
      row("copy", "Copy answer", null, "result"),
      row("repeat", "Try again", null, "running"),
      row("link", "View sources", null, "job-hits"),
    )}
    {label("Was this useful?")}
    {actions(btn("Yes", "result", false, "thup"), btn("No", "job-rate", false, "thdn"))}
  </>,
);
section("Chat recovery");
detail(
  "job-rate",
  "Answer feedback",
  "job-answer",
  <>
    {intro("What went wrong?")}
    {list(
      row("alert", "Incorrect information", null, "feedback"),
      row("clock", "Out of date", null, "feedback"),
      row("minus", "Missed instructions", null, "feedback"),
    )}
    {field("Details", "The answer left out the Midwest accounts.", 4)}
  </>,
  actions(btn("Cancel", "result"), btn("Send feedback", "result", true)),
);
detail(
  "job-disconnected",
  "Reconnecting",
  "chat",
  <>
    {pill("Connection lost", "alert", true)}
    {intro(title, "Your unsent message is still here.")}
    {work}
    {label("Draft")}
    {field("Message", "Use both regions.", 3)}
  </>,
  actions(btn("Check connection", "offline"), btn("Try again", "chat", true)),
);
detail(
  "job-long",
  "Earlier messages",
  "chat",
  <>
    {row("reload", "Load older messages", "Before 9:22 am", "chat")}
    <div className="bubble mine">{question}</div>
    <div className="flex">
      <Orb size={28} />
      <b>Atlas</b>
    </div>
    <p className="answer">
      I found 34 accounts in the sales plan. Six have open deals and no follow-up scheduled.
    </p>
    {plan}
  </>,
  actions(btn("Jump to latest", "result", true, "down")),
);
section("Task details");
detail(
  "job-task",
  "Task details",
  "task",
  <>
    {pill("Working", "play")}
    {intro(title, "3 of 4 steps · Both regions")}
    <progress aria-label="Steps" max={4} value={3} />
    {label("Working in parallel")}
    {list(
      row("check", "Read the sales plan", "34 accounts", "job-sheet"),
      row("reload", "Check replies", "Gmail and Slack", "job-helper"),
    )}
    {label("Files", "job-files")}
    {plan}
  </>,
  actions(btn("Stop", "job-stop"), btn("Open chat", "chat", true)),
);
detail(
  "job-helper",
  "Check replies",
  "job-task",
  <>
    {intro("Recent conversations", "Helping with Q4 territory research")}
    {list(
      row("check", "Read Gmail", "2 replies today", "job-hits"),
      row("alert", "Slack needs you", "Connection expired", "slack"),
    )}
    {label("From Gmail")}
    {person}
  </>,
  actions(btn("Reconnect Slack", "slack", true)),
);
detail(
  "job-stop",
  "Stop task",
  "task",
  <>
    {tile("stop")}
    {intro(
      "Stop this task?",
      "Atlas will stop checking replies. You can still read the steps already completed.",
    )}
    {work}
    {label("Working files")}
    {plan}
  </>,
  actions(btn("Keep working", "job-task"), btn("Stop", "job-stopped", true)),
);
section("Task outcomes");
for (const [id, status, note] of [
  ["stopped", "Stopped", "You stopped this task after 2 steps."],
  ["error", "Couldn’t finish", "Slack didn’t answer. Atlas saved the results from Gmail."],
  ["finished", "Finished", "6 accounts need a follow-up. Start with Bennett and Alvarez."],
] as const) {
  const done = id === "finished";
  detail(
    "job-" + id,
    "Task",
    "chat",
    <>
      {pill(status, done ? "check" : id === "error" ? "alert" : "stop", id === "error")}
      {intro(title, note)}
      <progress aria-label="Steps" max={4} value={done ? 4 : 2} />
      {label("Results so far")}
      {list(plan, renewal)}
      {label("Next step")}
      {done ? person : row("chat", "Continue in chat", "Use the results so far", "compose")}
    </>,
    actions(
      btn("Open chat", "chat"),
      done ? btn("View result", "result", true) : btn("Try again", "running", true),
    ),
  );
}
section("Attachments");
detail(
  "job-attachments",
  "Add to chat",
  "attach",
  <>
    {intro("Select files")}
    {tabs(["Recent"], ["Photos", "job-picture"], ["Drive", "job-files"])}
    {label("Today")}
    {list(
      plan,
      row("file", "Bennett quote.pdf", "210 KB", "job-pdf"),
      row("wave", "Meeting memo.m4a", "48 seconds", "job-audio"),
    )}
    {label("Selected")}
    {list(row("check", "Q4 sales plan", "1 file", "draft"))}
  </>,
  actions(btn("Cancel", "compose"), btn("Add file", "draft", true)),
);
detail(
  "job-upload",
  "Uploading",
  "draft",
  <>
    {intro("Adding 2 files")}
    <div className="card">
      <b>Bennett quote.pdf</b>
      <progress aria-label="Upload" max={100} value={64} />
      <small>64% uploaded</small>
    </div>
    {label("Ready")}
    {plan}
    {field("Message", "Check the quote against the plan.", 3)}
  </>,
  actions(btn("Cancel", "compose"), btn("View draft", "draft", true)),
);
detail(
  "job-limit",
  "Attachment issue",
  "draft",
  <>
    {pill("Couldn’t attach", "alert", true)}
    {intro("This video is too large", "Choose a smaller file or share a link from Drive.")}
    {list(
      row("play", "Pilot walkthrough.mov", "Video", "job-video"),
      row("folder", "Choose another file", null, "job-attachments"),
    )}
    {label("Still attached")}
    {plan}
  </>,
  actions(btn("Remove video", "draft", true)),
);
section("Voice memos");
const wave = (
  <div className="wave">
    {Array.from({ length: 38 }, (_, i) => (
      <i key={i} style={{ height: 6 + Math.abs(Math.cos(i * 1.6) * Math.sin(i * 0.22)) * 55 }} />
    ))}
  </div>
);
detail(
  "job-memo",
  "Voice memo",
  "attach",
  <>
    <div className="hero">
      <Orb size={82} state="recording" />
      <h2>0:48</h2>
      {wave}
      <p>Recording a memo for this chat</p>
    </div>
  </>,
  actions(btn("Discard", "compose"), btn("Stop", "job-audio", true, "stop")),
);
detail(
  "job-audio",
  "Meeting memo",
  "job-files",
  <>
    <div className="card">
      {wave}
      <div className="spread">
        <small>0:12</small>
        {key("play", "job-memo", "Play memo")}
        <small>0:48</small>
      </div>
    </div>
    {label("Transcript")}
    <p>Claire confirmed 40 seats for the renewal. Send the revised quote before Friday.</p>
    {person}
  </>,
  actions(btn("Attach to chat", "draft", true, "clip")),
);
detail(
  "job-nomic",
  "Microphone",
  "voice",
  <>
    {success(
      "mic",
      "Microphone access is off",
      "Allow microphone access to dictate a message or record a voice memo.",
    )}
    {actions(btn("Open permissions", "permissions", true))}
  </>,
  ask("Type a message"),
);
