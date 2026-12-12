import "./work-studio";
import "./work-chat";
import "./work-remote";
import {
  SALES_STARTERS,
  MARKETING_STARTERS,
  FINANCE_STARTERS,
  OPERATIONS_STARTERS,
} from "../../src/renderer/app/work/area-starters";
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
  avatar,
  person,
  worth,
  info,
  key,
} from "./parts";
section("Sales lists");
const ben = row(avatar("BA"), "Ben Alvarez", "Alvarez · Pilot", "second");
detail(
  "job-lists",
  "Lists",
  "sales",
  <>
    {intro("Lists", "3 saved in Sales")}
    {label("In progress")}
    <div className="card">
      <div className="spread">
        <b>Northeast pilots</b>
        {pill("Filling in", "reload")}
      </div>
      <progress aria-label="Rows filled" value={18} max={24} />
      <small>18 of 24 filled · Work email</small>
      {actions(btn("View list", "job-fill", true))}
    </div>
    {label("Saved")}
    {list(
      row("people", "Operations leads", "34 rows · Waiting on your yes", "job-listreview"),
      row("list", "October renewals", "6 rows · Yesterday", "job-deals"),
    )}
  </>,
  ask("Find people to sell to"),
);
detail(
  "job-fill",
  "Northeast pilots",
  "job-lists",
  <>
    {tabs(["People"], ["Work email", "job-listreview"])}
    {label("24 rows", "job-listreview", "Review")}
    {list(
      person,
      ben,
      row(avatar("SP"), "Samir Patel", "Work email", null, pill("Filling in", "reload")),
    )}
    {label("Selected row")}
    <div className="card">
      {info(
        ["Name", "Claire Bennett"],
        ["Title", "VP Operations"],
        ["Company", "Bennett"],
        ["Email", "claire@bennett.example"],
        ["Signal", "Asked about onboarding"],
      )}
      <small>Place and phone haven’t been added.</small>
    </div>
  </>,
  ask("Ask about this list"),
);
detail(
  "job-listreview",
  "Review list",
  "job-lists",
  <>
    {pill("Waiting on your yes", "hand")}
    {intro(
      "Fill in work emails?",
      "Atlas will look up the missing addresses before drafting any outreach.",
    )}
    {list(
      row("list", "Operations leads", "34 rows · 6 missing emails", "job-fill"),
      row("plug", "Apollo", "Look up work emails", "connectors"),
    )}
    {label("Next")}
    <p>Review the list again before starting a campaign.</p>
  </>,
  actions(btn("Not now", "job-lists"), btn("Fill in", "job-fill", true)),
);
section("Sales pipeline");
detail(
  "job-deals",
  "Deals",
  "sales",
  <>
    {tabs(["Open"], ["Gone quiet", "job-quiet"])}
    {label("Closing this month", "people", "Rolodex")}
    <div className="card">
      {worth("$48,000")}
      <h3>Bennett renewal</h3>
      <p>Negotiation · Closes Friday</p>
      {person}
      {actions(btn("Open deal", "deal", true))}
    </div>
    {label("Gone quiet")}
    {list(row("clock", "Alvarez pilot", "$18,000 · 12 days ago", "job-quiet"))}
  </>,
  ask("Ask about the pipeline"),
);
detail(
  "job-quiet",
  "Gone quiet",
  "job-deals",
  <>
    {worth("$18,000")}
    {intro("Alvarez pilot", "12 days since your last touch. The pilot was due to close on Friday.")}
    {ben}
    {label("Last touch")}
    <div className="card">
      <small>Gmail · 12 days ago</small>
      <h3>Which dates work?</h3>
      <p>Ben asked for two dates for a pilot. Atlas drafted a reply.</p>
      {actions(btn("Review reply", "second", true))}
    </div>
    {label("Next step")}
    {row("cal", "Find a time", "Check this week", "find")}
  </>,
  ask("Ask about Alvarez"),
);
detail(
  "job-salespeople",
  "People",
  "sales",
  <>
    {tabs(["Waiting on you"], ["Everyone", "people"])}
    {intro("Two people need a reply")}
    {label("Today")}
    {list(person, row("mail", "You owe 1 thing", "Confirm pricing for 40 seats", "review"))}
    {label("Earlier")}
    {list(ben, row("mail", "You owe 1 thing", "Suggest two dates", "second"))}
  </>,
  ask("Ask about a person"),
);
section("Campaign controls");
detail(
  "job-campaigns",
  "Campaigns",
  "sales",
  <>
    {intro("Campaigns")}
    {label("Running")}
    <div className="card">
      <small>Gmail · 24 people</small>
      <h3>Northeast pilots</h3>
      <progress aria-label="First email" max={24} value={16} />
      <div className="spread">
        <b>16 sent</b>
        <small>5 replied · 2 paused</small>
      </div>
      {actions(btn("Open campaign", "campaign", true))}
    </div>
    {label("Under way")}
    {list(
      row("mail", "6 drafts ready", "First email", "job-sequence"),
      row("pause", "Pause campaign", "Hold scheduled follow-ups", "job-pause"),
    )}
  </>,
  ask("Start a campaign"),
);
detail(
  "job-sequence",
  "Campaign steps",
  "campaign",
  <>
    {intro("Northeast pilots", "Gmail · 24 people")}
    {label("1 · First email")}
    <div className="card">
      {pill("6 ready for review", "mail")}
      <h3>A pilot for your team</h3>
      <p>Would a short pilot help you decide how many seats you need?</p>
      {actions(btn("Review drafts", "review", true))}
    </div>
    {label("2 · Follow-up")}
    {list(
      row("clock", "After 3 days", "Skip people who replied"),
      row("people", "Recent replies", "5 people", "job-salespeople"),
    )}
  </>,
  actions(btn("Pause", "job-pause"), btn("View campaign", "campaign", true)),
);
detail(
  "job-pause",
  "Pause campaign",
  "campaign",
  <>
    {tile("pause")}
    {intro(
      "Pause Northeast pilots?",
      "Atlas will hold the remaining emails and follow-ups. The 16 emails already sent will stay in Gmail.",
    )}
    {list(row("mail", "6 unsent drafts", "You can still read them", "job-sequence"))}
  </>,
  actions(btn("Keep running", "campaign"), btn("Pause", "job-paused", true)),
);
section("Work in progress");
detail(
  "job-paused",
  "Campaign",
  "job-campaigns",
  <>
    {pill("Paused", "pause")}
    {intro("Northeast pilots", "Atlas is stopped on this campaign.")}
    {list(
      row("mail", "16 sent", "5 replies so far", "job-salespeople"),
      row("doc", "6 drafts on hold", "First email", "job-sequence"),
    )}
    {label("Recent replies")}
    {list(person, ben)}
  </>,
  actions(btn("Resume campaign", "campaign", true, "play")),
);
detail(
  "job-underway",
  "Under way",
  "work",
  <>
    {intro("Under way", "3 tasks across your work")}
    {label("Sales")}
    {list(
      row(tile("list"), "Northeast pilots", "18 of 24 filled", "job-fill"),
      row(tile("research"), "Q4 territory research", "Reading notes", "task"),
    )}
    {label("Marketing")}
    {row(tile("pen"), "October announcement", "Making a picture", "job-making")}
  </>,
  ask(),
);
detail(
  "job-blank",
  "Sales",
  "work",
  <>
    {intro("Sales")}
    {success("sales", "Bring in your pipeline", "Connect your CRM to see deals and people here.")}
    {actions(btn("Connect an app", "connectors", true))}
    {label("Start something", "job-sales-start", "All")}
    {list(
      row("target", "People to sell to", null, "job-sales-start"),
      row("cal", "A plan for a call", null, "compose"),
    )}
  </>,
  ask("Ask about sales"),
);
section("Marketing shelves");
const shelves = [
  ["Made", "marketing"],
  ["Going out", "job-out"],
  ["Reads", "job-reads"],
  ["Channels", "job-channels"],
] as [string, string][];
const market = (i: number) => (
  <>
    {intro("Marketing")}
    {tabs([shelves[i]?.[0] ?? "Made"], ...shelves.filter((_, k) => i !== k))}
  </>
);
detail(
  "job-out",
  "Going out",
  "marketing",
  <>
    {market(1)}
    {label("Thursday")}
    <div className="card">
      {pill("9:00 am", "clock")}
      <h3>October newsletter</h3>
      <p>Field notes · Issue 04</p>
      {actions(btn("Read issue", "site"), btn("Review", "job-publish", true))}
    </div>
    {label("Waiting for review")}
    {row("globe", "Pilot landing page", "Private preview", "job-sitehistory")}
  </>,
  ask("Plan a launch"),
);
detail(
  "job-reads",
  "Reads",
  "marketing",
  <>
    {market(2)}
    {label("New this week")}
    <div className="card">
      <small>34 conversations · Yesterday</small>
      <h3>The words buyers use</h3>
      <p>Operations leads ask about the first week before they ask about pricing.</p>
      {actions(btn("See sources", "job-document"), btn("Read draft", "site", true))}
    </div>
    {label("Earlier")}
    {list(
      row("trend", "Which posts worked", "September", "result"),
      row("eye", "What competitors changed", "September", "documents"),
    )}
  </>,
  ask("Ask about a read"),
);
detail(
  "job-channels",
  "Channels",
  "marketing",
  <>
    {market(3)}
    {label("Connected", "connectors", "Manage")}
    {list(
      row("mail", "Gmail", "October newsletter · Thursday", "job-out"),
      row("globe", "Field notes", "Private preview", "site"),
    )}
    {label("Needs attention")}
    {list(row("slack", "Slack", "Reconnect to post", "slack"))}
    {label("Add a channel")}
    {row("plus", "Browse apps", "Marketing", "browse")}
  </>,
  ask("Ask about channels"),
);
section("Money sources");
detail(
  "job-reading",
  "Money",
  "finance",
  <>
    {pill("Reading…", "reload")}
    {intro("Updating your figures", "Last read at 9:12 am")}
    <div className="card">
      <small>Last known cash</small>
      <div className="metric">$128,450</div>
      <progress aria-label="Apps read" max={2} value={1} />
      <small>1 of 2 apps answered</small>
    </div>
    {label("Money apps")}
    {list(
      row("check", "QuickBooks", "Just now", "finance"),
      row("reload", "Stripe", "Reading…", "job-partial"),
    )}
  </>,
  actions(btn("View last figures", "finance", true)),
);
detail(
  "job-partial",
  "Money",
  "finance",
  <>
    {pill("Partial results", "alert", true)}
    {intro(
      "Stripe didn’t answer",
      "Its figures are left out. These totals only include QuickBooks.",
    )}
    <div className="card">
      <small>Cash · QuickBooks</small>
      <div className="metric">$128,450</div>
      {row("clock", "Overdue", "$4,200 · 3 invoices", "job-invoices")}
    </div>
    {label("Money apps", "connectors", "Manage")}
    {list(
      row("check", "QuickBooks", "9:12 am"),
      row("plug", "Stripe", "Try connecting again", "connectors"),
    )}
  </>,
  actions(btn("Read again", "job-reading", true, "reload")),
);
detail(
  "job-cut",
  "Money",
  "finance",
  <>
    {intro("Invoice coverage")}
    {pill("Newest 1,000 invoices", "info")}
    <p>Owed and overdue count only the newest 1,000 unpaid invoices from QuickBooks.</p>
    {label("Included")}
    {list(row("doc", "Owed to you", "$21,600"), row("clock", "Overdue", "$4,200", "job-invoices"))}
    {label("Source")}
    {row("plug", "QuickBooks", "Read at 9:12 am", "connectors")}
  </>,
  actions(btn("Read again", "job-reading", true, "reload")),
);
section("Finance details");
detail(
  "job-invoices",
  "Overdue",
  "finance",
  <>
    {intro("3 overdue invoices", "QuickBooks · 9:12 am")}
    <div className="card">
      <small>Total outstanding</small>
      <div className="metric">$4,200</div>
      <small>Included in the amount owed to you</small>
    </div>
    {label("Oldest first", "job-cut", "Coverage")}
    {list(
      row("doc", "Bennett · 1048", "$2,100 · 14 days late", "job-reminder"),
      row("doc", "Alvarez · 1052", "$1,200 · 8 days late", "job-reminder"),
      row("doc", "Bennett · 1055", "$900 · 2 days late", "job-reminder"),
    )}
  </>,
  ask("Draft payment reminders"),
);
detail(
  "job-reminder",
  "Invoice 1048",
  "job-invoices",
  <>
    {pill("14 days overdue", "clock")}
    {intro("Bennett")}
    <div className="card">
      <small>Outstanding</small>
      <div className="metric">$2,100</div>
      {person}
    </div>
    {label("Reminder")}
    {field("Subject", "Checking in on invoice 1048")}
    {field(
      "Message",
      "Hi Claire, could you confirm when we can expect payment on invoice 1048?",
      4,
    )}
  </>,
  actions(btn("Save draft", "job-invoices"), btn("Review", "draft", true)),
);
detail(
  "job-receipts",
  "Missing receipts",
  "ops",
  <>
    {intro("Travel expenses", "2 charges still need a receipt.")}
    {label("October")}
    {list(
      row("card", "Train ticket", "$86 · Oct 8", "attach"),
      row("card", "Airport transfer", "$42 · Oct 7", "attach"),
    )}
    {label("Look for receipts")}
    {list(
      row("mail", "Search Gmail", "Check for matching amounts", "compose"),
      row("camera", "Add a photo", "Attach to a charge", "attach"),
    )}
  </>,
  ask("Ask about these charges"),
);
section("Operations details");
detail(
  "job-open",
  "Still open",
  "ops",
  <>
    {tabs(["All"], ["You", "job-yours"], ["Atlas", "job-underway"])}
    {label("Due today")}
    {list(
      row("slack", "Reconnect Slack", "You · Since yesterday", "slack"),
      row("list", "Northeast pilots", "Atlas · Since 9:00 am", "job-fill"),
    )}
    {label("Later this week")}
    {list(
      row("file", "2 missing receipts", "You · 2 days · Due Friday", "job-receipts"),
      row("mail", "Pilot dates", "Them · 12 days", "job-quiet"),
    )}
    <small>Atlas looks again today at 2:00 pm.</small>
  </>,
  ask("Ask what’s still open"),
);
detail(
  "job-yours",
  "Waiting on you",
  "job-open",
  <>
    {tabs(["You"], ["All", "job-open"], ["Atlas", "job-underway"])}
    {intro("Two things to unblock")}
    <div className="card">
      {pill("Due today", "clock")}
      <h3>Reconnect Slack</h3>
      <p>Your post in #deals has been on hold since yesterday.</p>
      {actions(btn("Reconnect", "slack", true))}
    </div>
    {label("Friday")}
    {row("file", "Travel expenses", "2 receipts missing", "job-receipts")}
  </>,
  ask("Ask about a task"),
);
detail(
  "job-vendors",
  "Vendors",
  "ops",
  <>
    {worth("$320", true)}
    {intro("Compare meeting tools", "Annual cost for 40 seats · Yesterday")}
    {list(
      row("cal", "Google Meet", "Included in your current plan"),
      row("phone", "Zoom", "$320 more per year"),
      row("people", "Teams", "Waiting on a quote"),
    )}
    {label("Next step")}
    {row("mail", "Ask for the final quote", "Draft a note", "compose")}
  </>,
  ask("Compare another vendor"),
);
const appNames: Record<string, string> = {
  hubspot: "HubSpot",
  quickbooks: "QuickBooks",
  clickup: "ClickUp",
};
section("Start something");
for (const [back, title, starters] of [
  ["sales", "Sales", SALES_STARTERS],
  ["marketing", "Marketing", MARKETING_STARTERS],
  ["finance", "Finance", FINANCE_STARTERS],
  ["ops", "Operations", OPERATIONS_STARTERS],
] as const) {
  if (back === "ops") section("Starting a request");
  detail(
    "job-" + back + "-start",
    title,
    back,
    <>
      {intro("Start something")}
      {Array.from(new Set(starters.map((s) => s.kind))).map((kind) => (
        <div key={kind}>
          {label(kind.charAt(0).toUpperCase() + kind.slice(1))}
          {list(
            ...starters
              .filter((s) => s.kind === kind)
              .map((s) =>
                row(
                  s.mark ?? "spark",
                  s.title,
                  s.app
                    ? "Needs " + (appNames[s.app] ?? s.app.charAt(0).toUpperCase() + s.app.slice(1))
                    : undefined,
                  s.app
                    ? "connectors"
                    : s.id === "prospecting"
                      ? "job-fillask"
                      : s.whole && !s.acts
                        ? "running"
                        : "compose",
                ),
              ),
          )}
        </div>
      ))}
    </>,
    ask("Ask about " + title.toLowerCase()),
    key("search", "search"),
  );
}
detail(
  "job-fillask",
  "People to sell to",
  "job-sales-start",
  <>
    {pill("Sales", "sales")}
    {intro("Who are you looking for?")}
    {field("Your request", "Find me operations leads in the Northeast.", 4)}
    {label("Use with")}
    {list(
      row("plug", "Apollo", "Find people", "connectors"),
      row("list", "Northeast pilots", "Exclude 24 people", "job-fill"),
    )}
  </>,
  actions(btn("Start", "job-fill", true, "up")),
);
detail(
  "job-noapps",
  "Money apps",
  "finance",
  <>
    {intro("Connect a money app", "See cash, what’s owed and what’s overdue in Finance.")}
    {list(
      row("plug", "QuickBooks", "Invoices and spending", "connectors"),
      row("plug", "Stripe", "Payments", "connectors"),
      row("plug", "Xero", "Invoices and spending", "connectors"),
    )}
    {label("Without an app")}
    {row("upload", "Use a spreadsheet", "Add a file to chat", "attach")}
  </>,
  ask("Ask about money"),
);
