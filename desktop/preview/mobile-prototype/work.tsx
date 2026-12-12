import type { IconName } from "../../src/renderer/components/icon";
import {
  I,
  go,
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
  worth,
  section,
  page,
  detail,
  intro,
  person,
  renewal,
} from "./parts";
section("Work");
const area = (icon: IconName, title: string, sub: string, id: string = icon) => (
  <button className="card" onClick={() => go(id)}>
    <div className="spread">
      {tile(icon)}
      <I n="chev" />
    </div>
    <h3>{title}</h3>
    <small>{sub}</small>
  </button>
);
page(
  "work",
  "Work",
  "work",
  <>
    {ask("Ask about your work")}
    {label("Needs you · 6", "needs")}
    {list(
      row("mail", "2 emails to send", "Bennett and Alvarez", "review"),
      row("slack", "Post in #deals", null, "slack", pill("Paused", "pause")),
    )}
    {label("Areas", "job-underway", "Under way")}
    <div className="grid">
      {area("sales", "Sales", "6 open deals")}
      {area("marketing", "Marketing", "2 drafts")}
      {area("finance", "Finance", "3 overdue invoices")}
      {area("ops", "Operations", "4 routines")}
    </div>
    {label("Studio")}
    {list(row(tile("pen"), "Make", "Decks, documents and pictures", "make"))}
  </>,
);
const start = (id: string, ...items: [IconName, string][]) => (
  <>
    {label("Start something", id)}
    {list(...items.map(([icon, name]) => row(icon, name, null, "compose")))}
  </>
);
detail(
  "sales",
  "Sales",
  "work",
  <>
    {intro("Sales", "Deals, outreach and buyer follow-ups.")}
    {label("Needs you · 3", "needs")}
    {list(row("mail", "2 emails to send", "Claire Bennett and Ben Alvarez", "review"), renewal)}
    {label("Atlas noticed")}
    <div className="card">
      <small className="spread">Going cold {worth("$18,000")}</small>
      <h3>No reply from Alvarez in 12 days</h3>
      <small>Ben asked about dates for a pilot.</small>
      {actions(btn("See draft", "second", true))}
    </div>
    {label("Pipeline", "people", "Rolodex")}
    {list(
      row("sales", "Campaigns", "1 running", "job-campaigns"),
      row("list", "Lists", "3 saved", "job-lists"),
      row("people", "People", "34 contacts", "job-salespeople"),
      row("crm", "Deals", "6 open", "job-deals"),
    )}
    {start("job-sales-start", ["people", "People to sell to"], ["flag", "A plan for a call"])}
  </>,
  ask("Ask about a deal"),
);
detail(
  "campaign",
  "Campaign",
  "sales",
  <>
    {pill("Running", "play")}
    {intro("Northeast pilots", "24 people · Gmail")}
    <div className="card">
      <div className="spread">
        {[
          ["16", "Sent"],
          ["5", "Replied"],
          ["2", "Paused"],
        ].map(([n, t]) => (
          <div key={t}>
            <div className="metric">{n}</div>
            <small>{t}</small>
          </div>
        ))}
      </div>
      <progress aria-label="Sent" max="24" value="16" />
    </div>
    {label("Next up", "job-sequence", "Sequence")}
    {list(
      row("mail", "First email", "6 ready for review", "review"),
      row("clock", "Follow-up", "3 days after first email"),
    )}
    {label("Recent replies")}
    {person}
    {row(avatar("BA"), "Ben Alvarez", "Alvarez", "second")}
  </>,
  actions(btn("Pause", "job-pause"), btn("Review drafts", "review", true)),
);
section("Business areas");
const art = (alt = false) => (
  <button className={"art " + (alt ? "alt" : "")} onClick={() => go(alt ? "site" : "piece")}>
    <span>Q4</span>
    <strong>
      {alt ? "Field notes" : "Pipeline"}
      <br />
      {alt ? "Issue 04" : "review"}
    </strong>
    <span>{alt ? "OCTOBER" : "Q4  /  SALES"}</span>
  </button>
);
detail(
  "marketing",
  "Marketing",
  "work",
  <>
    {intro("Marketing")}
    {tabs(["Made"], ["Going out", "job-out"], ["Reads", "job-reads"], ["Channels", "job-channels"])}
    {label("Made this week", "make", "Make")}
    <div className="grid">
      <div>
        {art(true)}
        <b>Field notes</b>
        <small>Newsletter · Draft</small>
      </div>
      <div>
        {art()}
        <b>Pipeline review</b>
        <small>Deck · 6 slides</small>
      </div>
    </div>
    {label("Going out")}
    {list(
      row("marketing", "October newsletter", "Thursday · 9:00 am", "site"),
      row("globe", "Pilot landing page", "Waiting for review", "site"),
    )}
    {start(
      "job-marketing-start",
      ["mail", "A newsletter"],
      ["eye", "What competitors changed"],
      ["grid", "One banner in every size"],
    )}
  </>,
  ask("Ask about marketing"),
);
detail(
  "finance",
  "Finance",
  "work",
  <>
    {intro("Money")}
    <div className="card">
      <small>Cash</small>
      <div className="metric">$128,450</div>
      <div className="bars">
        {[48, 59, 61, 57, 51, 66, 79, 80, 74, 89, 85, 96].map((n, i) => (
          <i key={i} style={{ height: n + "%" }} />
        ))}
      </div>
      <small className="spread">
        12 weeks ago<span>Today</span>
      </small>
      {infoMoney()}
    </div>
    <small style={{ marginTop: 10 }}>QuickBooks · Read at 9:12 am</small>
    {label("Needs you")}
    {row("mail", "3 overdue invoices", "$4,200 · Review reminders", "job-invoices")}
    {start(
      "job-finance-start",
      ["trend", "Cash for the next 13 weeks"],
      ["list", "Payments matched to invoices"],
    )}
  </>,
  ask("Ask about money"),
  key("reload", "job-reading", "Read again"),
);
function infoMoney() {
  return (
    <div className="rule">
      {[
        ["Owed to you", "$21,600"],
        ["Overdue", "$4,200"],
        ["Spent this month", "$8,320"],
      ].map(([t, n]) => (
        <p className="spread" key={t}>
          {t}
          <b>{n}</b>
        </p>
      ))}
    </div>
  );
}
detail(
  "ops",
  "Operations",
  "work",
  <>
    {intro("Operations")}
    {label("Today", "calendar", "Calendar")}
    {list(
      row("cal", "Bennett renewal", "10:30 am · Brief ready", "meeting"),
      row("cal", "Pipeline review", "2:00 pm · 6 guests", "calendar"),
    )}
    {label("Still open", "job-open")}
    {list(
      row("slack", "Reconnect Slack", "1 post on hold", "slack"),
      row("file", "2 missing receipts", "Travel expenses", "job-receipts"),
    )}
    {label("Vendors", "job-vendors")}
    {row(
      "ops",
      "Compare meeting tools",
      "3 vendors · Updated yesterday",
      "documents",
      worth("$320", true),
    )}
    {label("Routines", "routines")}
    {row("repeat", "Morning brief", "Every weekday at 8 am", "routine")}
    {start("job-ops-start", ["cal", "A time that works"], ["ops", "Two vendors compared"])}
  </>,
  ask("Ask about operations"),
);
section("Studio");
detail(
  "make",
  "Make",
  "work",
  <>
    {intro("Make")}
    {ask("Say what to make", "job-create")}
    {tabs(["All areas"], ["Sales", "sales"], ["Marketing", "marketing"], ["Finance", "finance"])}
    {label("Recent")}
    <div className="grid">
      <div>
        {art()}
        <b>Pipeline review</b>
        <small>Deck · 9:12 am</small>
      </div>
      <div>
        {art(true)}
        <b>Field notes</b>
        <small>Site · Yesterday</small>
      </div>
    </div>
    {label("Files", "job-files")}
    {list(
      row("doc", "Bennett renewal brief", "Document · Yesterday", "brief"),
      row("grid", "Cash forecast", "Sheet · Monday", "finance"),
    )}
    {start(
      "job-create",
      ["doc", "Write a 1-page brief"],
      ["layers", "Make a 6-slide deck"],
      ["grid", "Make a cash forecast sheet"],
    )}
  </>,
);
detail(
  "piece",
  "Pipeline review",
  "make",
  <>
    {art()}
    <div className="spread">
      {key("chevl", null, "Previous slide")}
      <small>1 of 6</small>
      {key("chev", "job-slide", "Next slide")}
    </div>
    {actions(
      btn("Download", "job-download", false, "download"),
      btn("Share", "job-share", true, "upload"),
    )}
    {label("Versions", "job-versions")}
    {list(
      row("check", "Version 3", "Added Bennett pricing · 9:12 am"),
      row("clock", "Version 2", "Revised pipeline totals · 8:45 am"),
      row("clock", "Version 1", "First draft · Yesterday"),
    )}
    {label("Sources")}
    {renewal}
  </>,
  ask("Say what to change"),
);
detail(
  "site",
  "Field notes",
  "make",
  <>
    {art(true)}
    <div className="intro">
      <small>October · Issue 04</small>
      <h1>What buyers ask before they sign</h1>
      <p>
        We went back through 34 conversations. The most useful question came from an operations lead
        at Bennett.
      </p>
    </div>
    <div className="note">“What will my team need to do in the first week?”</div>
    {label("Site")}
    {row("globe", "Private preview", "Only you can see this version")}
    {actions(btn("Versions", "job-sitehistory"), btn("Publish", "job-publish", true))}
  </>,
  ask("Say what to change"),
);
