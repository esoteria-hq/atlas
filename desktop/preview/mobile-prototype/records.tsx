import { Orb } from "../../src/renderer/components/orb/Orb";
import {
  type Content,
  I,
  key,
  btn,
  actions,
  label,
  pill,
  avatar,
  tile,
  row,
  list,
  tabs,
  ask,
  search,
  worth,
  section,
  detail,
  intro,
  field,
  success,
  person,
  acme,
  slot,
  toggle,
  provider,
} from "./parts";
section("Calendar");
const guests = (
  <>
    {person}
    {row(avatar("ML"), "Marcus Lee", "Finance · Northwind")}
  </>
);
detail(
  "calendar",
  "Calendar",
  "more",
  <>
    <div className="spread">
      <h2>October 2026</h2>
      <div className="flex">
        {key("chevl", null, "Previous month")}
        {key("chev", null, "Next month")}
      </div>
    </div>
    <div className="week">
      {"MTWTFSS".split("").map((d, i) => (
        <small key={i}>{d}</small>
      ))}
      {Array.from({ length: 34 }, (_, i) =>
        i < 3 ? (
          <span key={i} />
        ) : (
          <button key={i}>
            <span className={i === 15 ? "dark" : ""}>{i - 2}</span>
            {[4, 8, 11, 16, 18, 21, 24, 28, 30].includes(i) && <i />}
          </button>
        ),
      )}
    </div>
    {label("Today · Tuesday 13", "find", "Find time")}
    {slot("10:30 am", "Acme renewal", "30 min · Brief ready", "meeting")}
    {slot("2:00 pm", "Pipeline review", "45 min · 6 guests", "piece")}
    {actions(btn("Record a meeting", "record", false, "mic"))}
  </>,
  ask("Ask about your calendar"),
  key("plus", "newmeeting", "New meeting"),
);
detail(
  "meeting",
  "Meeting",
  "calendar",
  <>
    {intro("Acme renewal", "Today, 10:30 to 11:00 am")}
    {actions(btn("Record audio", "record", false, "mic"), btn("Join", null, true, "out"))}
    {label("Guests · 2")}
    {guests}
    {tabs(["Brief"], ["Write-up", "writeup"], ["Transcript", "transcript"])}
    <div className="card">
      <small>Prepared at 9:10 am</small>
      <h3>Confirm the seat count</h3>
      <p>
        Priya wants to compare 40 and 50 seats before the board meets at 2 pm. Marcus has both
        quotes.
      </p>
      <div className="rule">{acme}</div>
    </div>
  </>,
  ask("Ask about this meeting"),
);
detail(
  "find",
  "Find time",
  "calendar",
  <>
    {intro("Meet with Priya")}
    {person}
    {label("Duration")}
    {tabs(["30 min"], ["15 min"], ["45 min"], ["1 hour"])}
    {label("Wednesday, October 14")}
    {list(
      row("clock", "9:00 to 9:30 am", "Everyone is free", "newmeeting"),
      row("clock", "1:30 to 2:00 pm", "Everyone is free", "newmeeting"),
    )}
    {label("Thursday, October 15")}
    {list(row("clock", "11:00 to 11:30 am", "Everyone is free", "newmeeting"))}
    <p>
      <small>Times shown in New York time.</small>
    </p>
  </>,
);
section("Meeting notes");
detail(
  "record",
  "Recording",
  "meeting",
  <>
    <div className="hero" style={{ marginTop: 40 }}>
      <Orb state="listening" size={88} />
      <h2>Acme renewal</h2>
      <div className="wave">
        {Array.from({ length: 40 }, (_, i) => (
          <i
            key={i}
            style={{ height: 5 + Math.abs(Math.cos(i * 1.3) * Math.sin(i * 0.18)) * 63 }}
          />
        ))}
      </div>
      <div className="metric">12:48</div>
      <small>Recording audio</small>
    </div>
    <div className="note">Make sure everyone knows you’re recording.</div>
    {label("In this meeting")}
    {guests}
  </>,
  actions(btn("Stop recording", "writeup", true, "stop")),
);
detail(
  "writeup",
  "Write-up",
  "meeting",
  <>
    {tabs(["Write-up"], ["Brief", "meeting"], ["Transcript", "transcript"])}
    {intro(
      "The board will review both quotes",
      "Priya confirmed 40 seats today. She wants room for 10 more in January.",
    )}
    {label("Next steps")}
    {list(
      row("mail", "Send both quotes", "Dana · Before 2 pm", "review"),
      row("crm", "Update the seat count", "40 seats · HubSpot", "deal"),
    )}
    {label("Decisions")}
    <div className="card">
      <h3>Keep annual billing</h3>
      <p>Marcus confirmed the budget covers the annual plan.</p>
      {row("wave", "Hear this part", "12:18 · Marcus", "transcript")}
    </div>
  </>,
  ask("Tell Atlas what to change"),
);
detail(
  "transcript",
  "Transcript",
  "writeup",
  <>
    {tabs(["Transcript"], ["Brief", "meeting"], ["Write-up", "writeup"])}
    {label("Recording · 24 min")}
    <div className="inset flex">
      {key("play", null, "Play")}
      <progress max="24" value="12" aria-label="Playback" />
      <small>12:18</small>
    </div>
    {[
      ["Priya Shah", "11:50", "We’re at forty right now. Could we add ten more in January?"],
      ["Dana Whitfield", "12:01", "Yes. I’ll send both quotes before the board meets."],
      ["Marcus Lee", "12:18", "We can stay on annual billing. It’s already in the budget."],
      ["Priya Shah", "12:34", "Perfect. The board meets at two."],
    ].map(([n, t, s]) => (
      <div key={t} className="rule">
        <div className="spread">
          <b>{n}</b>
          <small>{t}</small>
        </div>
        <p>{s}</p>
      </div>
    ))}
  </>,
  ask("Ask about this meeting"),
);
section("Scheduling and search");
detail(
  "newmeeting",
  "New meeting",
  "calendar",
  <>
    {field("Title", "Acme pricing follow-up")}
    {field("Guests", "Priya Shah")}
    {list(
      row("cal", "Wednesday, October 14"),
      row("clock", "9:00 to 9:30 am", "New York time", "find"),
      row("camera", "Add video call", null, null, <span className="switch on" />),
    )}
    {label("Calendar")}
    {row("cal", "Northwind", "dana@northwind.example")}
    {field("Notes", "Review the board’s decision.", 3)}
  </>,
  actions(btn("Cancel", "calendar"), btn("Review invite", "invite", true)),
);
detail(
  "invite",
  "Review invite",
  "newmeeting",
  <>
    {pill("Needs approval")}
    {intro("Acme pricing follow-up", "Wednesday, October 14 · 9:00 to 9:30 am")}
    {label("Going to")}
    {person}
    {label("Details")}
    {list(
      row("cal", "Northwind", "dana@northwind.example"),
      row("camera", "Google Meet", "Video link included"),
    )}
    <div className="note">Review the board’s decision.</div>
  </>,
  actions(btn("Edit", "newmeeting"), btn("Send invite", "calendar", true)),
);
detail(
  "search",
  "Search or ask",
  "home",
  <>
    <div className="search">
      <I n="search" />
      <input className="grow" aria-label="Search" defaultValue="Acme" />
      {key("x", "home")}
    </div>
    {row("spark", "Ask Atlas about Acme", null, "compose")}
    {label("Rolodex")}
    {list(row("ops", "Acme", "Company · 2 people", "company"), person, acme)}
    {label("Calendar")}
    {row("cal", "Acme renewal", "Today at 10:30 am", "meeting")}
    {label("Chats and files")}
    {row("chat", "Acme renewal prep", "Today at 9:12 am", "chat")}
    {row("file", "Acme pricing", "PDF · Yesterday", "documents")}
  </>,
);
section("Rolodex");
const company = row(tile("ops"), "Acme", "Software · 2 contacts", "company");
const topic = row("hash", "Annual pricing", "4 conversations", "topic");
detail(
  "people",
  "Rolodex",
  "more",
  <>
    {search("Find someone")}
    {tabs(["Everyone"], ["You owe"], ["Clients"], ["Prospects"], ["Going cold"])}
    {label("People · 34")}
    {person}
    {row(avatar("AR"), "Ana Ruiz", "Fieldline")}
    {row(avatar("CL"), "Cara Lin", "Harbor")}
    {row(avatar("ER"), "Elena Ruiz", "Contoso", "second")}
    {row(avatar("ML"), "Marcus Lee", "Northwind")}
    {label("Explore")}
    {list(
      row("ops", "Companies · 12", null, "company"),
      row("crm", "Deals · 6", null, "deal"),
      row("hash", "Topics · 8", null, "topic"),
    )}
  </>,
  null,
  key("plus", null, "Add someone"),
);
const record = (
  id: string,
  title: string,
  mark: Content,
  name: string,
  role: string,
  heading: string,
  summary: Content,
  links: Content,
  back = "people",
) =>
  detail(
    id,
    title,
    back,
    <>
      <div className="success" style={{ paddingTop: 10 }}>
        {mark}
        <h2>{name}</h2>
        <small>{role}</small>
      </div>
      {actions(btn("Remind me", null, false, "bell"), btn("Ask Atlas", "compose", true))}
      {tabs(["Overview"], ["History & touches", "history"], ["Details & notes", "notes"])}
      {label(heading)}
      <div className="card">{summary}</div>
      {label("Related")}
      {links}
    </>,
    null,
    key("more", null, "Options"),
  );
record(
  "person",
  "Person",
  avatar("PS"),
  "Priya Shah",
  "VP Operations · Acme",
  "About Priya",
  "Priya leads the renewal. She needs a board-ready quote by 2 pm and prefers short emails with both options side by side.",
  <>
    {company}
    {acme}
    {topic}
  </>,
);
record(
  "company",
  "Company",
  tile("ops"),
  "Acme",
  "Software · New York",
  "About the company",
  "Acme has 40 seats. Its operations team plans to add ten more in January. The annual plan comes up for renewal this month.",
  <>
    {person}
    {acme}
    {topic}
  </>,
);
section("Relationships");
record(
  "deal",
  "Deal",
  tile("crm"),
  "Acme renewal",
  "$48,000 · Negotiation",
  "About the deal",
  <>
    Board review today at 2 pm. Pricing depends on the number of seats.
    <div className="rule spread">
      <small>Expected close</small>
      <b>October 30</b>
    </div>
  </>,
  <>
    {person}
    {company}
    {row("cal", "Acme renewal", "Today at 10:30 am", "meeting")}
  </>,
);
record(
  "topic",
  "Topic",
  tile("hash"),
  "Annual pricing",
  "4 conversations · 2 companies",
  "About the topic",
  "Acme and Contoso both asked for an annual quote with the cost of adding seats midyear broken out separately.",
  <>
    {person}
    {company}
    {acme}
  </>,
);
detail(
  "history",
  "History & touches",
  "person",
  <>
    {intro("Priya Shah")}
    {label("Today")}
    {list(
      row("mail", "Requested two quotes", "Gmail · 8:42 am", "review"),
      row("cal", "Accepted Acme renewal", "Calendar · 8:30 am", "meeting"),
    )}
    {label("Monday, October 12")}
    {list(
      row("chat", "Seat count confirmed", "Slack · 3:10 pm", "topic"),
      row("file", "Shared pricing options", "Drive · 1:15 pm", "documents"),
    )}
    {label("Last week")}
    {acme}
  </>,
  ask("Ask about Priya"),
);
section("Documents and details");
detail(
  "notes",
  "Details & notes",
  "person",
  <>
    {intro("Priya Shah")}
    {list(
      row("mail", "priya@acme.example", "Work"),
      company,
      row("clock", "New York", "Local time · 9:41 am"),
    )}
    {label("Notes")}
    {field(
      "Only visible to you",
      "Send the comparison in the email body. Priya reads it on her phone.",
      4,
    )}
    {row("people", "Merge duplicate contacts")}
  </>,
  actions(btn("Save", "person", true)),
);
detail(
  "documents",
  "Documents",
  "more",
  <>
    {search("Find a document")}
    {tabs(["All"], ["Briefs"], ["Files"], ["Write-ups"])}
    {label("Today")}
    {list(
      row("sun", "Morning brief", "8:00 am · Daily", "brief"),
      row("layers", "Pipeline review", "6 slides · Sales", "piece"),
      row("doc", "Acme renewal", "Meeting brief · 9:10 am", "meeting"),
    )}
    {label("Yesterday")}
    {row("file", "Acme pricing", "PDF · 2 pages", "deal")}
    {row("grid", "Cash forecast", "Sheet · 13 weeks", "finance")}
    {row("globe", "Field notes", "Website · Version 2", "site")}
    {label("Last week")}
    {row("doc", "Acme discovery call", "Write-up · 24 min", "writeup")}
  </>,
  ask("Ask about your documents"),
);
detail(
  "brief",
  "Morning brief",
  "documents",
  <>
    <small>Tuesday, October 13 · 8:00 am</small>
    {intro(
      "Two renewals need you by noon",
      "Acme’s board meets at 2 pm. Contoso is waiting for pilot dates.",
    )}
    {label("First up")}
    <div className="card">
      {worth("$48,000")}
      <h3>Confirm Acme’s seats</h3>
      <p>
        Bring pricing for 40 and 50 seats to your call. Send both quotes before the board meets.
      </p>
      {row("cal", "Acme renewal", "10:30 am · Brief ready", "meeting")}
    </div>
    {label("Also today")}
    {row("mail", "Send Elena two dates", "Contoso · Draft ready", "second")}
    {row("layers", "Review the sales deck", "Pipeline review · 2 pm", "piece")}
  </>,
  ask("Ask about this brief"),
);
section("Routines");
detail(
  "routines",
  "Routines",
  "more",
  <>
    {ask("Describe a routine", "newroutine")}
    {label("Suggested for you")}
    <div className="card">
      <small className="flex">
        <I n="repeat" />
        Every Monday at 9 am
      </small>
      <h3>Deals gone cold</h3>
      <p>Find open deals with no reply in two weeks and draft a follow-up for each.</p>
      {actions(btn("Set up", "newroutine", true))}
    </div>
    {label("Your routines · 4")}
    {list(
      row("sun", "Morning brief", "Weekdays at 8 am", "routine"),
      row("sales", "Pipeline review", "Tuesdays at noon", "routine"),
      row("finance", "Receipt check", "Fridays at 4 pm", "routine"),
      row("cal", "Week ahead", "Sundays at 6 pm", "routine"),
    )}
    {label("Atlas’s own")}
    {row("eye", "Account news", "Watching 12 companies", "brings")}
  </>,
  null,
  key("plus", "newroutine", "New routine"),
);
detail(
  "routine",
  "Routine",
  "routines",
  <>
    {pill("Active", "repeat")}
    {intro("Morning brief", "Every weekday at 8 am · New York")}
    <div className="card">
      Read my inbox and calendar. Show me which deals need a reply before my first call.
      <div className="rule">{actions(btn("Edit"), btn("Run now", "brief", true))}</div>
    </div>
    {label("What it can read")}
    {list(
      row("mail", "Gmail", "dana@northwind.example", "connectors"),
      row("cal", "Google Calendar", "Northwind", "connectors"),
    )}
    {label("Run history")}
    {row("check", "Two renewals need you by noon", "Today at 8:00 am", "brief")}
    {row("check", "Three deals to revisit", "Yesterday at 8:00 am", "brief")}
  </>,
  actions(btn("Pause routine", null, false, "pause")),
);
detail(
  "newroutine",
  "New routine",
  "routines",
  <>
    {field("Name", "Deals gone cold")}
    {field(
      "What should Atlas do?",
      "Find open deals with no reply in two weeks and draft a follow-up for each.",
      4,
    )}
    {label("When")}
    {list(row("repeat", "Every Monday"), row("clock", "9:00 am", "New York time"))}
    {label("Apps")}
    {row("mail", "Gmail and HubSpot", "Connected", "connectors")}
    <div className="note">Drafts wait in Needs you for review.</div>
  </>,
  actions(btn("Cancel", "routines"), btn("Create routine", "routines", true)),
);
section("Activity and memory");
detail(
  "activity",
  "Activity",
  "more",
  <>
    {label("This month")}
    <div className="card spread">
      {worth("$5,000")}
      {worth("$320", true)}
      <small>14 answers</small>
    </div>
    {tabs(["All"], ["Actions"], ["Written"], ["Dismissed"])}
    {label("Today")}
    {row("mail", "Sent pricing note to Priya", "9:41 am · Gmail", "receipt")}
    {row("layers", "Made Pipeline review", "9:12 am · 6 slides", "piece")}
    {row("book", "Learned how you share prices", "8:42 am · From Gmail", "fact")}
    {row("sun", "Wrote your morning brief", "8:00 am · Routine", "brief")}
    {label("Yesterday")}
    {row("globe", "Updated Field notes", "4:15 pm · Make", "site")}
    {row("check", "Compared meeting tools", "3:10 pm · Operations", "ops")}
  </>,
  null,
  key("search", "search"),
);
detail(
  "memory",
  "What Atlas knows",
  "more",
  <>
    {search("Search memory")}
    {label("Recently learned")}
    {list(
      row("mail", "Put both prices in the email", "Priya Shah · Today", "fact"),
      row("people", "Marcus reviews annual budgets", "Acme · Yesterday", "history"),
    )}
    {label("About you")}
    {list(
      row("people", "Context", "Northwind · Sales", "fact"),
      row("book", "Facts", "18 saved", "fact"),
      row("sales", "How you sell", "7 saved", "fact"),
      row("gear", "Preferences", "4 saved", "fact"),
      row("wave", "Your voice", "Short, direct emails", "fact"),
    )}
    {row("inbox", "Archived memory", "3 items")}
  </>,
  ask("Tell Atlas something"),
);
detail(
  "fact",
  "Memory",
  "memory",
  <>
    {pill("Preferences")}
    {intro(
      "Put both prices in the email",
      "When sending renewal quotes to Priya, include both seat counts in the message itself.",
    )}
    {label("Where this came from")}
    {list(row("mail", "Acme pricing", "Gmail · Today at 8:42 am", "history"), person)}
    {label("Evidence")}
    <div className="note">
      “Can you include both options in the email? I’m on my phone before the board meeting.”
    </div>
    {label("Used in")}
    {row("doc", "Acme renewal brief", "Today at 9:10 am", "meeting")}
  </>,
  actions(btn("Archive", "memory"), btn("Correct", "compose", true)),
);
section("Connectors");
detail(
  "connectors",
  "Connectors",
  "more",
  <>
    {search("Search apps")}
    {label("Needs attention")}
    {list(
      row(
        tile("slack"),
        "Slack",
        "Northwind · Sign in again",
        "slack",
        pill("Reconnect", "alert", true),
      ),
    )}
    {label("Connected")}
    {list(
      row(provider("google"), "Google", "Mail, calendar and files", "tools"),
      row(provider("microsoft"), "Microsoft", "Outlook and OneDrive", "tools"),
      row(tile("crm"), "HubSpot", "Contacts and deals", "tools"),
    )}
    {label("Browse apps")}
    {row("work", "Productivity")}
    {row("sales", "Sales")}
    {row("marketing", "Marketing")}
    {row("eng", "Engineering")}
    {row("plus", "Add custom MCP")}
  </>,
  null,
  key("plus", null, "Add connector"),
);
detail(
  "slack",
  "Slack",
  "connectors",
  <>
    {success(
      "slack",
      "Reconnect Slack",
      "Your sign-in expired. Sign in again to let Atlas resume work in Northwind.",
    )}
    {label("Waiting on Slack")}
    {list(row("chat", "Post in #deals", "Acme renewal · Nothing posted", "needs"))}
    {label("Access")}
    {list(
      row("shield", "Manage tools", null, "tools"),
      row("people", "Northwind", "dana@northwind.example"),
    )}
    <p>
      <small>Reconnect with the same account. You can review the post in Needs you.</small>
    </p>
  </>,
  actions(btn("Not now", "later"), btn("Reconnect", null, true, "out")),
);
detail(
  "tools",
  "Manage tools",
  "connectors",
  <>
    {intro("Google", "dana@northwind.example")}
    {label("Mail")}
    {list(
      toggle("Search mail", true, "Always allow"),
      toggle("Create drafts", true, "Auto-review"),
      toggle("Send email", true, "Needs approval"),
    )}
    {label("Calendar")}
    {list(
      toggle("Read calendar", true, "Always allow"),
      toggle("Invite guests", true, "Needs approval"),
    )}
    {label("Files")}
    {list(
      toggle("Search Drive", true, "Auto-review"),
      toggle("Share a file", false, "Needs approval"),
    )}
  </>,
  actions(btn("Refresh tools", null, false, "reload")),
);
