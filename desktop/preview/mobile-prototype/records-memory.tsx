import {
  section,
  detail,
  row,
  list,
  pill,
  success,
  tabs,
  key,
  label,
  intro,
  actions,
  btn,
  field,
  toggle,
} from "./parts";
const remembered = "Put both prices in the email";
const recent = row("mail", remembered, "Claire Bennett · Today", "fact");
const archive = row("inbox", "Archived memory", "3 items", "rec-archive");
const notes = [
  ["about", "About you", "You’re Hannah Kowalski.", "You work in New York."],
  ["context", "Context", "Your team works on annual renewals.", "David Park reviews budgets."],
  ["facts", "Facts", "Bennett has 40 seats.", "The board meets at 2 pm."],
  [
    "selling",
    "How you sell",
    "Operations teams at growing companies.",
    "A confirmed pilot with a start date.",
  ],
  ["preferences", "Preferences", remembered, "Put the deadline in the first line."],
  ["voice", "Your voice", "Use short, direct sentences.", "Sign emails with your first name."],
] as const;
section("Memory overview");
detail(
  "rec-overview",
  "What Atlas knows",
  "memory",
  <>
    {label("You and how you work", "rec-about", "Details")}
    {list(...notes.map(([id, n]) => row(null, n, null, "rec-" + id)))}
    {label("What Atlas remembers", "rec-recent", "Recent")}
    {recent}
    {list(
      row("sun", "Your briefs", null, "rec-briefs"),
      archive,
      row("shield", "Don’t relearn", null, "rec-markers"),
    )}
  </>,
  actions(btn("Find", "rec-find"), btn("Remember", "rec-remember", true)),
);
detail(
  "rec-find",
  "Find in memory",
  "memory",
  <>
    {field("Search memory", "Bennett")}
    {label("Facts")}
    {row("book", "Bennett has 40 seats.", "October 12", "rec-facts")}
    {label("Preferences")}
    {recent}
    {label("Recently learned")}
    {row("mail", "Bennett’s board meets at 2 pm.", "Today · Gmail", "rec-recent")}
  </>,
);
detail(
  "rec-remember",
  "Remember",
  "memory",
  <>
    {field(
      "What should Atlas remember?",
      "Put both seat counts in the email when sending Claire a renewal quote.",
      4,
    )}
    {label("Save under")}
    {row("gear", "Preferences", null, "rec-preferences")}
  </>,
  actions(btn("Cancel", "memory"), btn("Remember", "rec-preferences", true)),
);
for (const [i, [id, name, first, second]] of notes.entries()) {
  if (i % 3 === 0) section(i === 0 ? "Memory files" : "Selling and writing");
  detail(
    "rec-" + id,
    name,
    "rec-overview",
    <>
      {tabs([name], ["Overview", "rec-overview"], ["Recently learned", "rec-recent"])}
      {label(id === "facts" ? "Rewritten 9:30 am · next 10:30 am" : "Saved in memory")}
      {[first, second].map((line, j) => (
        <div className="card" key={line}>
          <small>
            {id === "selling"
              ? j
                ? "A win looks like"
                : "Who buys it"
              : j
                ? "October 12 · Gmail"
                : "You · Today"}
          </small>
          <p>{line}</p>
          {actions(
            btn("Edit", "rec-edit"),
            btn("Remove", "rec-removed"),
            btn("Forget", "rec-forget"),
          )}
        </div>
      ))}
      {id === "facts" && (
        <>
          {label("Dropped", "rec-archive", "Archive")}
          {row("undo", "Bennett is testing 30 seats.", "Undo", "rec-restored")}
        </>
      )}
    </>,
    actions(btn("Add a line", "rec-remember", true, "plus")),
    key("search", "rec-find"),
  );
}
section("New and archived memories");
detail(
  "rec-recent",
  "Recently learned",
  "memory",
  <>
    {label("This week")}
    {list(recent, row("wave", "Keep email openings short", "Your voice", "rec-voice"))}
    {label("Heard, not yet kept")}
    <div className="card">
      <small>David Park · Slack · #deals</small>
      <p>“Hannah usually sends the numbers on Fridays.”</p>
      {actions(btn("Dismiss", "memory"), btn("Keep", "rec-facts", true))}
    </div>
  </>,
);
detail(
  "rec-archive",
  "Archived memory",
  "memory",
  <>
    {intro("Earlier notes", "Restore a line to use it again.")}
    {[
      "Bennett is testing 30 seats.",
      "Send reports on Fridays.",
      "Start with a short greeting.",
    ].map((s, i) => (
      <div className="card" key={s}>
        <small>{["Facts", "Preferences", "Your voice"][i]}</small>
        <p>{s}</p>
        {actions(btn("Forget", "rec-forget"), btn("Restore", "rec-restored", true))}
      </div>
    ))}
  </>,
);
detail(
  "rec-restored",
  "Facts",
  "rec-archive",
  <>
    {pill("Restored", "check")}
    {intro("Bennett is testing 30 seats.", "Added back to Facts.")}
    {label("Also saved")}
    {row("book", "Bennett has 40 seats.", "October 12", "rec-facts")}
  </>,
  actions(btn("Open Facts", "rec-facts", true)),
);
section("Memory controls");
detail(
  "rec-edit",
  "Edit memory",
  "fact",
  <>
    {label("Preferences")}
    {field("Saved words", "Put both quotes in the email to Claire.", 4)}
    {row("mail", "Where this came from", "Gmail · Bennett pricing", "fact")}
    {label("Other options")}
    {list(
      row("minus", "Remove from memory", "You can undo this", "rec-removed"),
      row("trash", "Forget everywhere", "Permanent", "rec-forget"),
    )}
  </>,
  actions(btn("Cancel", "fact"), btn("Save changes", "fact", true)),
);
detail(
  "rec-removed",
  "Preferences",
  "memory",
  <>
    {label("Removed just now")}
    <div className="card">
      <s>{remembered}</s>
      {actions(btn("Undo", "rec-preferences", false, "undo"))}
    </div>
    {label("Still saved")}
    {row("book", "Put the deadline in the first line.", null, "rec-preferences")}
    {archive}
  </>,
);
detail(
  "rec-briefs",
  "Your briefs",
  "memory",
  <>
    {label("Morning brief")}
    <div className="card">
      <p>Start with deals that need a reply before noon.</p>
      {actions(btn("Edit", "rec-edit"), btn("Forget", "rec-forget"))}
    </div>
    {label("Meeting briefs")}
    {list(
      toggle("Outside meetings only", true, "Include meetings with someone outside your company."),
      row("trash", "Forget this preference", null, "rec-forget"),
    )}
  </>,
);
section("Forgetting a memory");
detail(
  "rec-forget",
  "Forget everywhere",
  "fact",
  <>
    {intro(
      "Forget this permanently?",
      "Atlas will erase these words everywhere it can and keep a short marker to avoid learning them again.",
    )}
    <div className="card">
      <small>Preferences</small>
      <p>{remembered}</p>
    </div>
    <div className="note">You can’t undo this.</div>
  </>,
  actions(btn("Cancel", "fact"), btn("Forget", "rec-forgot", true)),
);
detail(
  "rec-forgot",
  "Memory",
  "memory",
  success(
    "check",
    "Forgotten everywhere",
    "Atlas checked for those words and found no remaining copies.",
  ),
  actions(btn("View marker", "rec-markers"), btn("Done", "memory", true)),
);
detail(
  "rec-partial",
  "Memory",
  "memory",
  <>
    {pill("Incomplete", "alert", true)}
    {intro("Some copies remain", "Atlas still found this wording in one place.")}
    {list(
      row("check", "Active memory", "Removed"),
      row("check", "Archive", "Removed"),
      row("alert", "Chat history", "Still present"),
    )}
  </>,
  actions(btn("Back to memory", "memory", true)),
);
section("Memory exceptions");
detail(
  "rec-markers",
  "Don’t relearn",
  "memory",
  <>
    {intro("Topics to skip", "Removing a marker lets Atlas learn that topic again.")}
    <div className="card">
      <small>Today</small>
      <p>Renewal email format</p>
      {actions(btn("Remove marker", "memory"))}
    </div>
  </>,
);
detail(
  "rec-no-match",
  "Find in memory",
  "memory",
  <>
    {field("Search memory", "Quarterly travel")}
    {success(
      "search",
      "No matching memories",
      "Try another phrase or tell Atlas what it should remember.",
    )}
  </>,
  actions(btn("Remember", "rec-remember", true)),
);
detail(
  "rec-unreadable",
  "What Atlas knows",
  "memory",
  <>
    {pill("Partly available", "alert", true)}
    {intro("I couldn’t read Facts", "Your other memory sections are available.")}
    {list(recent, archive)}
  </>,
  actions(btn("Try again", "memory", true, "reload")),
);
