import { useState } from "react";
import { Button } from "../../src/renderer/components/ui/button";
import { atom } from "nanostores";
import { useStore } from "@nanostores/react";
import { Orb } from "../../src/renderer/components/orb/Orb";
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
  acme,
} from "./parts";
const greeting = (
  <div className="hero">
    <Orb size={58} />
    <h2>Tuesday 9:41 AM · Ready, Dana</h2>
    <p>Atlas is stopped on 1 thing.</p>
    <small>Acme renewal at 10:30 am</small>
    <small>{worth("$5,000")} this month</small>
  </div>
);
const prompt = (
  <>
    {ask()}
    {tabs(
      ["Prep for Acme", "meeting"],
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
    {row("cal", "Acme renewal", "10:30 am · 30 min", "meeting")}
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
      ["Stopping 1", "slack"],
      ["Questions 1", "question"],
      ["Approvals 4", "review"],
      ["Set aside", "aside"],
      ["Done", "done"],
    )}
    {label("Stopping Atlas")}
    {blocker}
    {label("Today")}
    {list(
      row("mail", "2 emails to send", "Priya Shah and Elena Ruiz", "review"),
      row("cal", "Invite Priya to the follow-up", "Tomorrow at 9:00 am", "invite"),
      row("chat", "Which region should I use?", "Q4 territory research", "question"),
      row("crm", "Update the Acme deal", "HubSpot · $48,000", "deal"),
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
      row("cal", "Calendar", "Acme renewal at 10:30 am", "calendar"),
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
  "Hi Priya,\n\nCan we use the first ten minutes today to confirm the seat count? I’ll bring both pricing options so you have the numbers for the board.\n\nDana";
const subject = "Pricing for today’s review";
const draft = atom({ to: "priya@acme.example", subject, mail });
function Review() {
  const { to, subject, mail } = useStore(draft);
  return (
    <>
      <div className="spread">
        <small className="flex">
          <I n="mail" />
          Gmail
        </small>
        {pill("Needs approval")}
      </div>
      {intro(subject)}
      {info(["From", "dana@northwind.example"], ["To", to])}
      <div className="card" style={{ whiteSpace: "pre-line", lineHeight: 1.55 }}>
        {mail}
      </div>
      {label("Behind this draft", "person", "History")}
      {row("mail", "Priya asked for both options", "Today at 8:42 am", "person")}
      {row("cal", "Acme renewal", "10:30 am · Google Calendar", "meeting")}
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
        {info(
          ["To", to],
          ["From", "dana@northwind.example"],
          ["Status", "Sent with your approval"],
        )}
        <small className="rule">{mail.slice(0, 82)}…</small>
      </div>
      {label("Related")}
      {person}
      {acme}
    </>
  );
}
section("Review a draft");
detail(
  "review",
  "1 of 2 emails",
  "needs",
  <Review />,
  actions(btn("Not now", "later"), btn("Edit", "edit", false, "pen"), btn("Send", "receipt", true)),
  key("more", "later"),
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
      row("target", "Northeast only", "18 accounts", "task"),
      row("globe", "Both regions", "34 accounts", "task"),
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
    {intro("Contoso pilot dates")}
    {info(["From", "dana@northwind.example"], ["To", "Elena Ruiz · elena@contoso.example"])}
    <div className="card">
      Hi Elena,
      <br />
      <br />
      Would either Tuesday or Thursday work for a pilot kickoff? I can bring our implementation lead
      to walk through the first week.
      <br />
      <br />
      Dana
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
    {label("Today")}
    {row("chat", "Q4 territory research", "Waiting for your answer", "chat", pill("Question"))}
    {row("chat", "Acme renewal prep", "Both options are ready.", "chat", <small>9:12</small>)}
    {row(
      "chat",
      "Globex renewal terms",
      "The terms changed on Monday.",
      "chat",
      <small>8:35</small>,
    )}
    {label("Yesterday")}
    {row("chat", "Contoso pilot", "I drafted a note to Elena.", "second")}
    {row("chat", "Fabrikam pilot nudge", "I set it aside until Wednesday.", "later")}
    {row("chat", "Acme update for #deals", "Slack needs you to reconnect.", "slack")}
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
    <p className="answer">
      I found 34 accounts in the sales plan. Six have open deals and no follow-up scheduled.
    </p>
    <div className="sources">
      {row(tile("grid"), "Q4 sales plan", "Spreadsheet · 34 rows", "documents")}
    </div>
    {row("list", "2 of 4 steps complete", null, "task", <small>View task</small>)}
    <div className="card">
      <small className="flex">
        <I n="chat" />
        Question for you
      </small>
      <h3>Which region should I use?</h3>
      <small>The plan covers the Northeast. The account list includes the Midwest too.</small>
      {actions(btn("Northeast", "task"), btn("Both regions", "task", true))}
    </div>
  </>,
  <Composer reply />,
  <div className="chatKeys">
    {key("pen", "compose", "New chat")}
    {key("more", "task", "Task details")}
  </div>,
);
detail(
  "task",
  "Task",
  "chat",
  <>
    {pill("Working", "spark")}
    {intro("Q4 territory research", "Checking 34 accounts in both regions.")}
    <progress aria-label="Steps" max="4" value="2" />
    {label("Steps · 2 of 4")}
    {list(
      row("check", "Read the sales plan", "34 accounts"),
      row("check", "Match contacts to deals", "6 open deals"),
      row("reload", "Find recent conversations", "Gmail and Slack"),
      row("clock", "Rank accounts by next step"),
    )}
    {label("Working files")}
    {row("doc", "Q4 sales plan", "Spreadsheet · 34 rows", "documents")}
    {row("browser", "Cloud computer", "Sign in to continue", "screen")}
  </>,
  actions(btn("Stop"), btn("Open chat", "result", true)),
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
    {row("cal", "Prep for Acme", "Today at 10:30 am", "meeting")}
    {row("mail", "Check my unread emails", null, "chat")}
  </>
);
const files = (
  <>
    {label("Recent in Atlas")}
    {row("grid", "Q4 sales plan", "Spreadsheet · Monday", "draft")}
    {row("file", "Acme pricing", "PDF · Yesterday", "documents")}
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
      Start with Acme and Contoso. Together they account for <b>$66,000</b> of the open pipeline.
      Neither has a follow-up scheduled.
    </p>
    <div className="card">
      <small>Open deals · Both regions</small>
      {(
        [
          ["Acme", "$48,000", 100],
          ["Contoso", "$18,000", 37.5],
          ["Globex", "$12,000", 25],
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
      {key("copy", null, "Copy")}
      {key("thup", null, "Helpful")}
      {key("thdn", null, "Not helpful")}
    </div>
    {actions(btn("Review follow-ups", "review", true))}
  </>,
  <Composer reply />,
);
