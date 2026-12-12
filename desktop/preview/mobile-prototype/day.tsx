import { useState } from "react";
import { Button } from "../../src/renderer/components/ui/button";
import { atom } from "nanostores";
import { useStore } from "@nanostores/react";
import { Orb } from "./orb";
import {
  I,
  tile,
  go,
  key,
  btn,
  actions,
  label,
  pill,
  row,
  list,
  tabs,
  ask,
  search,
  worth,
  profile,
  blocker,
  section,
  page,
  updates,
  detail,
  intro,
  info,
  field,
  success,
  person,
  renewal,
} from "./parts";
const greeting = (
  <div className="hero">
    <Orb size={58} />
    <h2>Tuesday 9:41 AM · Ready, Hannah</h2>
    <p>Atlas is stopped on 1 thing.</p>
    <small>Bennett renewal at 10:30 am</small>
    <small>{worth("$5,000")} this month</small>
  </div>
);
const prompt = (
  <>
    {ask()}
    {tabs(
      ["Prep for Bennett", "meeting"],
      ["Check my unread emails", "chat"],
      ["Summarize my open work", "result"],
    )}
  </>
);
section("Your day");
page(
  "home",
  "Home",
  "home",
  <>
    {greeting}
    {prompt}
    {label("Stopping Atlas", "needs", "All 6")}
    {blocker}
    {updates}
    {label("Meetings · 2", "calendar", "Calendar")}
    {row("cal", "Bennett renewal", "10:30 am · 30 min", "meeting")}
    {row("cal", "Pipeline review", "2:00 pm · 45 min", "calendar")}
  </>,
);
page(
  "needs",
  "Needs you",
  "needs",
  <>
    {tabs(
      ["All 6"],
      ["Stopping 1", "blockers"],
      ["Questions 1", "questions"],
      ["Approvals 4", "approvals"],
      ["Set aside", "aside"],
      ["Done", "done"],
    )}
    {label("Stopping Atlas")}
    {blocker}
    {label("Today", "approvals", "Approvals")}
    {list(
      row("mail", "2 emails to send", "Claire Bennett and Ben Alvarez", "review"),
      row("cal", "Invite Claire to the follow-up", "Tomorrow at 9:00 am", "invite"),
      row("chat", "Which region should I use?", "Q4 territory research", "question"),
      row("crm", "Update the Bennett deal", "HubSpot · $48,000", "crm-update"),
    )}
  </>,
  { right: key("layers", "activity") },
);
page(
  "more",
  "More",
  "more",
  <>
    {search()}
    {label("Your workspace")}
    {list(
      row("cal", "Calendar", "Bennett renewal at 10:30 am", "calendar"),
      row("people", "Rolodex", null, "people"),
      row("repeat", "Routines", "4 watching", "routines"),
      row("doc", "Documents", null, "documents"),
    )}
    {label("Atlas")}
    {list(
      row("layers", "Activity", null, "activity"),
      row("book", "What Atlas knows", null, "memory"),
      row("plug", "Connectors", "Slack needs attention", "connectors"),
      row("gear", "Settings", null, "settings"),
    )}
  </>,
  { right: profile },
);
const mail =
  "Hi Claire,\n\nCan we use the first ten minutes today to confirm the seat count? I’ll bring both pricing options so you have the numbers for the board.\n\nHannah";
const subject = "Pricing for today’s review";
const draft = atom({ to: "claire@bennett.example", subject, mail });
export function Review({ pending = false }: { pending?: boolean }) {
  const { to, subject, mail } = useStore(draft);
  return (
    <>
      <div className="spread">
        <small className="flex">
          <I n="mail" />
          Gmail
        </small>
        {pill(pending ? "Queued" : "Needs approval")}
      </div>
      {intro(subject)}
      {info(["From", "hannah@sales.example"], ["To", to])}
      <div className="card" style={{ whiteSpace: "pre-line", lineHeight: 1.55 }}>
        {mail}
      </div>
      {label("Behind this draft", "person", "History")}
      {row("mail", "Claire asked for both options", "Today at 8:42 am", "person")}
      {row("cal", "Bennett renewal", "10:30 am · Google Calendar", "meeting")}
    </>
  );
}
function Edit() {
  const { to, subject, mail } = useStore(draft);
  return (
    <form
      id="draft"
      onSubmit={(event) => {
        event.preventDefault();
        const data = new FormData(event.currentTarget);
        draft.set({
          to: String(data.get("To")),
          subject: String(data.get("Subject")),
          mail: String(data.get("Message")),
        });
        go("review");
      }}
    >
      {field("To", to)}
      {field("Subject", subject)}
      {field("Message", mail, 10)}
      <small>Review your changes before sending.</small>
    </form>
  );
}
function Receipt() {
  const { to, subject, mail } = useStore(draft);
  return (
    <>
      {success("check", "Email sent", "Today at 9:41 am · Gmail")}
      <div className="card">
        <h3>{subject}</h3>
        {info(["To", to], ["From", "hannah@sales.example"], ["Status", "Sent with your approval"])}
        <small className="rule">{mail.slice(0, 82)}…</small>
      </div>
      {label("Related")}
      {person}
      {renewal}
    </>
  );
}
section("Review a draft");
detail(
  "review",
  "1 of 2 emails",
  "needs",
  <Review />,
  actions(btn("Not now", "later"), btn("Edit", "edit", false, "pen"), btn("Send", "undo", true)),
  key("more", "options", "Draft options"),
);
detail(
  "edit",
  "Edit draft",
  "review",
  <Edit />,
  actions(
    btn("Cancel", "review"),
    <Button variant="primary" form="draft" type="submit">
      Review changes
    </Button>,
  ),
);
detail(
  "receipt",
  "Sent",
  "activity",
  <Receipt />,
  actions(btn("Activity", "activity"), btn("Next email", "second", true)),
);
section("Decisions");
detail(
  "later",
  "Not now",
  "needs",
  <>
    {intro(
      "When should this come back?",
      "Set this card aside. Atlas will wait for your decision.",
    )}
    {label("Remind me")}
    {list(
      row("clock", "Later today", "At 2:00 pm", "aside"),
      row("sun", "Tomorrow", "Wednesday at 9:00 am", "needs"),
      row("cal", "Next week", "Monday at 9:00 am", "needs"),
    )}
    {label("Or")}
    {list(row("inbox", "Set aside", "Keep it in Needs you", "needs"))}
  </>,
  actions(btn("Cancel", "needs")),
);
detail(
  "question",
  "Question",
  "needs",
  <>
    {intro("Which region should I use?", "Q4 territory research")}
    <div className="note">
      Your sales plan covers the Northeast, but the account list also includes the Midwest.
    </div>
    {label("Choose a region")}
    {list(
      row("target", "Northeast only", "18 accounts", "running"),
      row("globe", "Both regions", "34 accounts", "running"),
    )}
    {label("Source")}
    {row("doc", "Q4 sales plan", "Updated Monday", "documents")}
  </>,
  ask("Give another answer"),
);
detail(
  "second",
  "2 of 2 emails",
  "needs",
  <>
    {pill("Needs approval")}
    {intro("Alvarez pilot dates")}
    {info(["From", "hannah@sales.example"], ["To", "Ben Alvarez · ben@alvarez.example"])}
    <div className="card">
      Hi Ben,
      <br />
      <br />
      Would either Tuesday or Thursday work for a pilot kickoff? I can bring our implementation lead
      to walk through the first week.
      <br />
      <br />
      Hannah
    </div>
    {label("Behind this draft")}
    {row("mail", "Pilot timeline", "Yesterday · Gmail")}
  </>,
  actions(btn("Not now", "later"), btn("Edit"), btn("Send", null, true)),
);
section("Conversations");
page(
  "chats",
  "Chats",
  "chats",
  <>
    {search("Search chats")}
    {label("In progress")}
    {list(
      row("chat", "Q4 territory research", "Which region should I use?", "chat", pill("Needs you")),
      row("browser", "Supplier portal", "Waiting for sign-in", "screen", pill("Paused")),
    )}
    {label("Today", "approvals", "Approvals")}
    {row("chat", "Bennett renewal prep", "Both options are ready.", "chat", <small>9:12</small>)}
    {row("chat", "Park renewal terms", "The terms changed on Monday.", "chat", <small>8:35</small>)}
    {label("Yesterday")}
    {row("chat", "Alvarez pilot", "I drafted a note to Ben.", "second")}
    {row("chat", "Pilot reminder", "I set it aside until Wednesday.", "later")}
    {row("chat", "Bennett update for #deals", "Slack needs you to reconnect.", "slack")}
    {label("Last week")}
    {row("chat", "Expenses and the SaaStr ticket", "Two receipts are still missing.", "finance")}
  </>,
  { right: key("plus", "compose", "New chat") },
);
const question = "Which accounts should I focus on next quarter?";
detail(
  "chat",
  "Q4 territory research",
  "chats",
  <>
    <small className="center">Today · 9:22 am</small>
    <UserMessage />
    <div className="flex">
      <Orb size={26} />
      <b>Atlas</b>
    </div>
    {row("list", "2 of 4 steps · Waiting for you", null, "task")}
    <p className="answer">
      I found 34 accounts in the sales plan. Six have open deals and no follow-up scheduled.
    </p>
    <div className="sources">
      {row(tile("grid"), "Q4 sales plan", "Spreadsheet · 34 rows", "documents")}
    </div>
    <div className="card">
      <small className="flex">
        <I n="chat" />
        Question for you
      </small>
      <h3>Which region should I use?</h3>
      <small>The plan covers the Northeast. The account list includes the Midwest too.</small>
      {actions(btn("Northeast", "running"), btn("Both regions", "running", true))}
    </div>
  </>,
  <Composer reply />,
  <div className="chatKeys">
    {key("pen", "compose", "New chat")}
    {key("more", "job-chatmenu", "Chat menu")}
  </div>,
);
detail(
  "task",
  "Task",
  "chat",
  <>
    {pill("Waiting for you", "pause")}
    {intro("Q4 territory research", "Choose a region before Atlas checks for recent replies.")}
    <progress aria-label="Steps" max="4" value="2" />
    {label("Steps · 2 of 4")}
    {list(
      row("check", "Read the sales plan", "34 accounts"),
      row("check", "Match contacts to deals", "6 open deals"),
      row("clock", "Find recent conversations", "Gmail and Slack"),
      row("clock", "Rank accounts by next step"),
    )}
    {label("Working files", "job-task", "Details")}
    {row("doc", "Q4 sales plan", "Spreadsheet · 34 rows", "documents")}
  </>,
  actions(btn("Stop", "job-stop"), btn("Answer question", "question", true)),
);
section("Ask Atlas");
const inputText = atom("");
const message = atom(question);
const response = atom("Use both regions.");
function Composer({
  initial = "",
  file = false,
  reply = false,
}: {
  initial?: string;
  file?: boolean;
  reply?: boolean;
}) {
  const saved = useStore(inputText);
  const [text, setText] = useState(reply ? "" : saved || initial);
  const ready = !!text.trim();
  const send = () => {
    if (!ready) {
      go("voice");
      return;
    }
    if (reply) response.set(text);
    else message.set(text);
    inputText.set("");
    go(reply ? "result" : "chat");
    setText("");
  };
  const action = (
    <button className="dark icon" aria-label={ready ? "Send" : "Speak"} onClick={send}>
      <I n={ready ? "up" : "mic"} />
    </button>
  );
  const add = (
    <button
      className="icon"
      aria-label="Add to chat"
      onClick={() => {
        inputText.set(text);
        go("attach");
      }}
    >
      <I n="plus" />
    </button>
  );
  const placeholder = reply ? "Reply to Atlas" : "Talk to Atlas, or type";
  return (
    <div className={"ask composer " + (ready || file ? "expanded" : "")}>
      {file && (
        <div className="flex attached">
          {tile("grid")}
          <div className="grow">
            <b>Q4 sales plan</b>
            <small>Spreadsheet · 34 rows</small>
          </div>
          {key("x", "compose", "Remove file")}
        </div>
      )}
      <textarea
        aria-label={placeholder}
        placeholder={placeholder}
        rows={initial ? 2 : 1}
        value={text}
        onChange={(e) => {
          setText(e.target.value);
          e.target.style.height = "auto";
          e.target.style.height = e.target.scrollHeight + "px";
        }}
      />
      {add}
      {action}
    </div>
  );
}
function UserMessage({ reply = false }: { reply?: boolean }) {
  const text = useStore(reply ? response : message);
  return <div className="bubble mine">{text}</div>;
}
const starters = (
  <>
    <div className="hero" style={{ marginTop: 54 }}>
      <Orb size={86} />
      <h2>What can I do for you?</h2>
    </div>
    {label("Try asking")}
    {row("people", "Who needs a follow-up?", "From your open deals", "draft")}
    {row("cal", "Prep for Bennett", "Today at 10:30 am", "meeting")}
    {row("mail", "Check my unread emails", null, "chat")}
  </>
);
const files = (
  <>
    {label("Recent in Atlas")}
    {row("grid", "Q4 sales plan", "Spreadsheet · Monday", "draft")}
    {row("file", "Bennett pricing", "PDF · Yesterday", "documents")}
    {row("layers", "Pipeline review", "6 slides · Today", "piece")}
  </>
);
const picker = (
  <>
    <div className="choices">
      {(
        [
          ["camera", "Camera"],
          ["grid", "Photos"],
          ["folder", "Files"],
        ] as const
      ).map(([icon, title]) => (
        <button key={title} onClick={() => go("draft")}>
          {tile(icon)}
          {title}
        </button>
      ))}
    </div>
    {files}
  </>
);
detail("compose", "New chat", "chats", starters, <Composer />);
detail(
  "voice",
  "Listening",
  "compose",
  <>
    <div className="hero" style={{ marginTop: 86 }}>
      <Orb size={128} state="listening" />
      <div className="wave">
        {Array.from({ length: 43 }, (_, i) => (
          <i
            key={i}
            style={{ height: 6 + Math.abs(Math.sin(i * 1.23) * Math.sin(i * 0.22)) * 64 }}
          />
        ))}
      </div>
      <h2>{question}</h2>
      <p>Tap Done to review your words.</p>
    </div>
  </>,
  actions(btn("Cancel", "compose"), btn("Done", "spoken", true, "check")),
);
detail(
  "attach",
  "Add to chat",
  "compose",
  <>
    {intro("Choose a source")}
    {picker}
    {label("From your apps")}
    {list(
      row("folder", "Google Drive", null, "documents"),
      row("folder", "OneDrive", null, "documents"),
    )}
  </>,
  actions(btn("Cancel", "compose")),
);
section("Chat details");
detail(
  "spoken",
  "Review dictation",
  "voice",
  <>
    {intro("How does this sound?", "Edit your words before sending.")}
    <div className="hero" style={{ marginTop: 72 }}>
      <Orb state="held" size={96} />
      <div className="wave">
        {Array.from({ length: 39 }, (_, i) => (
          <i
            key={i}
            style={{ height: 6 + Math.abs(Math.cos(i * 1.6) * Math.sin(i * 0.22)) * 55 }}
          />
        ))}
      </div>
      <small>Voice · 0:04</small>
      {btn("Record again", "voice", false, "mic")}
    </div>
  </>,
  <Composer initial={question} />,
);
detail("draft", "With an attachment", "compose", starters, <Composer initial={question} file />);
detail(
  "result",
  "Territory research",
  "chat",
  <>
    <UserMessage reply />
    <div className="flex">
      <Orb size={26} />
      <b>Atlas</b>
    </div>
    <p className="answer">
      Start with Bennett and Alvarez. Together they account for <b>$66,000</b> of the open pipeline.
      Neither has a follow-up scheduled.
    </p>
    <div className="card">
      <small>Open deals · Both regions</small>
      {(
        [
          ["Bennett", "$48,000", 100],
          ["Alvarez", "$18,000", 37.5],
          ["Park", "$12,000", 25],
        ] as const
      ).map(([name, value, width]) => (
        <div key={name} className="bar">
          <div className="spread">
            <b>{name}</b>
            <span>{value}</span>
          </div>
          <div>
            <i style={{ width: width + "%" }} />
          </div>
        </div>
      ))}
      <div className="rule">
        {row("grid", "Q4 sales plan", "34 accounts · 6 open deals", "documents")}
      </div>
    </div>
    <div className="flex">
      {key("copy", "job-answer", "Copy")}
      {key("thup", "job-answer", "Helpful")}
      {key("thdn", "job-answer", "Not helpful")}
    </div>
    {actions(btn("Review follow-ups", "review", true))}
  </>,
  <Composer reply />,
);
