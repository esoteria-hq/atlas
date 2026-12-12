import {
  section,
  detail,
  row,
  list,
  avatar,
  pill,
  success,
  tabs,
  key,
  label,
  intro,
  actions,
  btn,
  field,
  info,
  search,
  person,
  renewal,
  ask,
} from "./parts";
const company = row("ops", "Bennett", "Software · New York", "company");
const topic = row("hash", "Annual pricing", "4 conversations", "topic");
const david = row(avatar("DP"), "David Park", "Finance · Sales team");
const ben = row(avatar("BA"), "Ben Alvarez", "Alvarez", "second");
section("Rolodex relationships");
detail(
  "rec-filter",
  "Relationships",
  "people",
  <>
    {tabs(["Everyone", "people"], ["You owe", "rec-owed"], ["Going cold", "rec-cold"])}
    {label("Work")}
    {list(
      ...["Clients", "Prospects", "Partners", "Investors", "Advisors", "Vendors", "Colleagues"].map(
        (n) => row(null, n, null, "people"),
      ),
    )}
    {label("Other")}
    {list(
      ...["Not sure yet", "No reply yet", "Pitches", "Personal"].map((n) =>
        row(null, n, null, "people"),
      ),
    )}
  </>,
);
detail(
  "rec-owed",
  "You owe",
  "people",
  <>
    {search("Find a person")}
    {tabs(["You owe"], ["Everyone", "people"], ["Going cold", "rec-cold"], ["More", "rec-filter"])}
    {label("Today")}
    {list(person, row("mail", "Send both quotes", "Before 2 pm", "rec-commitment"))}
    {label("Tomorrow")}
    {list(ben, row("cal", "Offer two pilot dates", "By noon", "second"))}
    {row("people", "Within reach", "See possible introductions", "rec-reach")}
  </>,
);
detail(
  "rec-cold",
  "Going cold",
  "people",
  <>
    {tabs(["Going cold"], ["Everyone", "people"], ["You owe", "rec-owed"])}
    {intro("Quiet for 12 days or more")}
    <div className="card">
      {ben}
      <div className="rule">
        <small>Last contact · September 28</small>
        <p>
          Ben wanted to try the product before the next team meeting. The pilot dates are still
          open.
        </p>
      </div>
      {actions(btn("Draft a check-in", "second", true))}
    </div>
  </>,
);
section("Rolodex discovery");
detail(
  "rec-reach",
  "Within reach",
  "people",
  <>
    {intro("People you could meet", "Ask someone you already know for an introduction.")}
    {label("Via Claire Bennett")}
    <div className="card">
      {row(avatar("SP"), "Samir Patel", "Operations")}
      <p>Claire mentioned Samir in your pricing conversation.</p>
      {row("mail", "Read the note", "October 12", "rec-source")}
      {actions(btn("Ask for the intro", "rec-intro", true))}
    </div>
  </>,
);
detail(
  "rec-intro",
  "Ask for an intro",
  "rec-reach",
  <>
    {label("Ask only")}
    {person}
    {field(
      "Message for Atlas",
      "Draft a note asking Claire to introduce me to Samir Patel about the rollout.",
      4,
    )}
    <div className="note">
      This opens a new chat. You can review the message before it goes to Claire.
    </div>
  </>,
  actions(btn("Start chat", "compose", true)),
);
detail(
  "rec-fill",
  "Rolodex",
  "people",
  <>
    {intro("Building your Rolodex", "Atlas has 12 more people to read about.")}
    {label("Ready to open")}
    {list(person, david, ben)}
    {label("Needs attention")}
    <div className="card">
      {pill("Interrupted", "alert", true)}
      <p>Slack stopped syncing. Atlas is still reading Gmail.</p>
      {row("slack", "Reconnect Slack", "Sales team", "slack")}
    </div>
  </>,
);
section("Updating a person");
detail(
  "rec-add",
  "Add someone",
  "people",
  <>
    {intro(
      "Who should Atlas add?",
      "Include a name, company or email address to help Atlas find the right person.",
    )}
    {field(
      "Tell Atlas",
      "Add Claire Bennett, VP Operations at Bennett. Her email is claire@bennett.example.",
      4,
    )}
    {label("Already in your Rolodex")}
    {person}
  </>,
  actions(btn("Cancel", "people"), btn("Ask Atlas", "compose", true)),
);
detail(
  "rec-options",
  "Page options",
  "person",
  <>
    {person}
    {label("This page")}
    {list(
      row("pen", "Fix something", null, "rec-fix"),
      row("bell", "Remind me", null, "rec-remind"),
      row("people", "Merge pages", null, "rec-merge"),
      row("clock", "Change history", null, "rec-changes"),
    )}
    {label("Open")}
    {list(
      row("flag", "Who owes what", null, "rec-promises"),
      row("doc", "Source note", null, "rec-source"),
    )}
  </>,
);
detail(
  "rec-fix",
  "Fix this page",
  "rec-options",
  <>
    {person}
    {label("Current note")}
    <div className="card">Claire wants a single annual quote.</div>
    {field(
      "Tell Atlas what to change",
      "Claire now needs two annual quotes, for 40 seats and 50 seats.",
      4,
    )}
    {row("clock", "Previous changes", null, "rec-changes")}
  </>,
  actions(btn("Cancel", "person"), btn("Ask Atlas", "person", true)),
);
section("Reminders and promises");
detail(
  "rec-remind",
  "Remind me",
  "person",
  <>
    {person}
    {field("Reminder", "Follow up after the board meeting.", 2)}
    {label("When")}
    {list(row("cal", "Today", "Tuesday, October 13"), row("clock", "4:00 pm", "New York time"))}
  </>,
  actions(btn("Cancel", "person"), btn("Set reminder", "rec-reminded", true)),
);
detail(
  "rec-reminded",
  "Reminder",
  "person",
  <>
    {success("bell", "Today at 4 pm", "Follow up after the board meeting.")}
    {list(person, renewal)}
  </>,
  actions(btn("Remove", "person"), btn("Change", "rec-remind", true)),
);
detail(
  "rec-promises",
  "Who owes what",
  "person",
  <>
    {person}
    {label("Your move")}
    <div className="card">
      <small>Today · Before 2 pm</small>
      <h3>Send both quotes</h3>
      <p>Include the cost of ten extra seats in January.</p>
      {actions(btn("Remind me", "rec-remind"), btn("Do it", "rec-commitment", true))}
    </div>
    {label("Waiting on Claire")}
    {row("clock", "Confirm the seat count", "After the board meeting", "history")}
  </>,
  ask("Ask about next steps"),
);
section("Merging and undoing");
detail(
  "rec-merge",
  "Merge pages",
  "rec-options",
  <>
    {label("Keep")}
    {person}
    {field("Find another person", "Claire")}
    {list(
      row(avatar("CB"), "Claire B.", "claire@bennett.example", null, pill("Selected", "check")),
    )}
    <div className="note">
      Atlas will combine both pages under Claire Bennett and update their links. You can undo this
      in History.
    </div>
  </>,
  actions(btn("Cancel", "person"), btn("Merge pages", "rec-changes", true)),
);
detail(
  "rec-changes",
  "Change history",
  "rec-options",
  <>
    {person}
    {label("Today")}
    <div className="card">
      <small>You · 9:40 am</small>
      <h3>Merged Claire B.</h3>
      <p>Combined the two contact pages and updated three links.</p>
      {actions(btn("Undo merge", "rec-merge", false, "undo"))}
    </div>
    {label("Yesterday")}
    <div className="card">
      <small>Atlas · 3:10 pm</small>
      <p>Added a note about annual pricing from your recent email.</p>
      {actions(btn("Undo", "rec-conflict", false, "undo"))}
    </div>
  </>,
);
detail(
  "rec-conflict",
  "Change history",
  "rec-changes",
  <>
    {pill("Couldn’t undo", "alert", true)}
    {intro(
      "This page changed again",
      "A later merge touched the same notes. Undo the merge first or tell Atlas what to correct.",
    )}
    {label("Later change")}
    {row("people", "Merged Claire B.", "Today at 9:40 am", "rec-changes")}
    {label("Original note")}
    {row("mail", "Annual pricing", "Yesterday at 3:10 pm", "rec-source")}
  </>,
  actions(btn("Fix this page", "rec-fix", true)),
);
section("Rolodex page status");
detail(
  "rec-source",
  "Source note",
  "history",
  <>
    {pill("Gmail", "mail")}
    {intro("Bennett pricing", "Claire Bennett · October 12")}
    <div className="card">
      <p>Could you put both prices in the email? I’m on my phone before the board meeting.</p>
      <p>Samir can help with the rollout once we’ve picked a plan.</p>
    </div>
    {label("Mentioned here")}
    {list(person, topic)}
  </>,
);
detail(
  "rec-missing",
  "Rolodex",
  "people",
  success(
    "people",
    "Not in your Rolodex",
    "The page may have moved or been merged with another contact.",
  ),
  actions(btn("Back to Rolodex", "people", true)),
);
detail(
  "rec-leftout",
  "Personal",
  "people",
  <>
    {pill("Left out", "eye")}
    {intro("Ben Alvarez", "You asked Atlas to leave Ben out.")}
    {info(["Relationship", "Personal"], ["Last change", "October 12"])}
    {label("History")}
    {row("clock", "You changed this page", "Yesterday at 3:10 pm", "rec-changes")}
  </>,
  ask("Tell Atlas what to change"),
);
const details = [
  [
    "company",
    "Companies",
    "Bennett",
    company,
    list(row("globe", "bennett.example", "Website"), person, renewal),
    "Claire confirmed the evaluation period",
    "Shared the rollout plan",
  ],
  [
    "deal",
    "Deals",
    "Bennett renewal",
    renewal,
    <>
      {info(
        ["Stage", "Negotiation"],
        ["HubSpot", "Proposal sent"],
        ["Amount", "$48,000"],
        ["Close date", "October 30"],
      )}
      {list(company, person)}
    </>,
    "Requested two annual quotes",
    "Confirmed the current 40 seats",
  ],
  [
    "topic",
    "Topics",
    "Annual pricing",
    topic,
    list(person, ben, company, row("ops", "Alvarez", "Pilot", "second")),
    "Asked about adding seats midyear",
    "Compared annual and monthly plans",
  ],
] as const;
for (const [id, title, name, entry, body, now, last] of details) {
  section("Rolodex · " + title);
  const history = "rec-" + id + "-history",
    notes = "rec-" + id + "-notes";
  detail(
    "rec-" + id,
    title,
    "people",
    <>
      {search("Search " + title.toLowerCase())}
      {tabs([title], ["Everyone", "people"], ["Relationships", "rec-filter"])}
      {label("Recently updated")}
      {list(
        entry,
        id === "company"
          ? row("ops", "Alvarez", "1 contact", "second")
          : id === "deal"
            ? row("crm", "Alvarez pilot", "Discovery", "second")
            : row("hash", "Pilot dates", "Ben Alvarez", "second"),
      )}
      {label("Related")}
      {list(person, ben)}
    </>,
  );
  detail(
    history,
    title,
    id,
    <>
      {intro(name)}
      {tabs(["History & touches"], ["Overview", id], ["Details & notes", notes])}
      {label("Today")}
      {row("mail", now, "Claire Bennett · 8:42 am", "rec-source")}
      {label("Monday, October 12")}
      {row("cal", last, "Meeting · 3:10 pm", "meeting")}
      {row("chat", "Discussed the board review", "Slack · 1:15 pm", "history")}
    </>,
    ask("Ask about this history"),
  );
  detail(
    notes,
    title,
    id,
    <>
      {intro(name)}
      {tabs(["Details & notes"], ["Overview", id], ["History & touches", history])}
      {label("On this page")}
      {body}
      {label("Notes")}
      <p>Compare both options before Tuesday’s board meeting.</p>
    </>,
    ask("Tell Atlas what to change"),
    key("more", "rec-options"),
  );
}
