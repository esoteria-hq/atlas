import { Orb } from "./orb";
import {
  actions,
  ask,
  btn,
  detail,
  field,
  info,
  intro,
  key,
  label,
  list,
  page,
  pill,
  row,
  section,
  success,
  tabs,
  updates,
  worth,
} from "./parts";
section("Atlas status");
function status(
  id: string,
  title: string,
  heading: string,
  note: string,
  action: string,
  next: string,
) {
  page(
    id,
    title,
    "home",
    <>
      <div className="hero">
        <Orb size={68} state="held" />
        <h2>Tuesday 9:41 AM · Hannah</h2>
      </div>
      <div className="card">
        {pill(title, "alert", true)}
        <h3>{heading}</h3>
        <p>{note}</p>
        {actions(btn(action, next, true))}
      </div>
      {updates}
    </>,
  );
}
status(
  "no-engine",
  "Unavailable",
  "Atlas couldn’t start",
  "Your Mac didn’t respond. Check the connection or choose a different computer.",
  "Check connection",
  "cfg-hosts",
);
status(
  "stopped",
  "Emergency stop",
  "All work is paused",
  "Review what stopped before letting Atlas run again.",
  "Review and resume",
  "cfg-stop",
);
status(
  "payment",
  "Payment failed",
  "Update your payment method",
  "Your last payment didn’t go through. Check the billing details for your plan.",
  "Open billing",
  "cfg-billing",
);
section("AI availability");
status(
  "plan-limit",
  "Usage limit",
  "Your chat limit is reached",
  "Try again after the limit resets or choose another model to continue now.",
  "Switch model",
  "cfg-overview",
);
status(
  "key-refused",
  "Key refused",
  "Check your model key",
  "The provider rejected the saved key. Replace it to start new requests.",
  "Check providers",
  "cfg-apis",
);
page(
  "routine-model",
  "Background work",
  "home",
  <>
    <div className="hero">
      <Orb size={68} />
      <h2>Nothing needs you right now</h2>
    </div>
    {ask()}
    {row(
      "clock",
      "Routines use your ChatGPT plan",
      "Add a separate key for background tasks to keep your chat allowance.",
      "cfg-background",
    )}
    {label("Running today", "routines", "Routines")}
    {list(
      row("sun", "Morning brief", "Ready at 8:00 am", "brief"),
      row("eye", "Renewals", "Watching for new replies", "routine"),
    )}
  </>,
);
section("Approval preferences");
detail(
  "draft-mode",
  "Needs approval",
  "options",
  <>
    {intro("Emails to Claire", "Choose when Atlas should bring you a draft.")}
    {list(
      row("check", "Needs approval", "Review messages before sending.", "review"),
      row("people", "Allow these recipients", "Review who will be included.", "allow-contact"),
      row("mail", "Send without a draft", "Check the rule first.", "no-draft"),
    )}
    {label("Settings")}
    {row("shield", "Manage rules", null, "rules")}
  </>,
);
detail(
  "allow-contact",
  "Allow recipients",
  "draft-mode",
  <>
    {intro(
      "Allow future messages?",
      "Atlas could email this recipient without asking you to review each message.",
    )}
    {label("Recipient")}
    {list(row("people", "Claire Bennett", "claire@bennett.example", "person"))}
    {label("From")}
    {row("mail", "Gmail", "hannah@sales.example")}
    <div className="note">You can remove the rule in Auto-review.</div>
  </>,
  actions(btn("Cancel", "draft-mode"), btn("Add rule", "rules", true)),
);
detail(
  "no-draft",
  "Send without a draft",
  "draft-mode",
  <>
    {intro(
      "Change how Atlas sends?",
      "A new rule would let Atlas send messages without showing you a draft.",
    )}
    {label("Now")}
    {row("shield", "Review first", "You approve each message.")}
    {label("Proposed")}
    {row("mail", "Send directly", "Only for recipients allowed by your rules.")}
    {row("gear", "Inspect rules", null, "rules")}
  </>,
  actions(btn("Keep drafts", "review"), btn("Review rule", "cfg-rule", true)),
);
section("Questions on a page");
detail(
  "ask-page",
  "Ask about this deal",
  "deal",
  <>
    {row("crm", "Bennett renewal", "Negotiation · $48,000", "deal")}
    {label("Suggested questions")}
    {list(
      row("chat", "What changed this week?", null, "page-answer"),
      row("people", "Who needs to sign off?"),
      row("mail", "When did Claire last reply?"),
    )}
    {label("Recent")}
    {row("clock", "Show the latest pricing", "Yesterday", "page-answer")}
  </>,
  ask("Ask about Bennett"),
);
detail(
  "page-answer",
  "On this deal",
  "ask-page",
  <>
    <div className="bubble mine">What changed this week?</div>
    <Orb size={30} />
    <p className="answer">
      Claire confirmed 40 seats. She’ll take both pricing options to the board on Friday.
    </p>
    {label("Sources")}
    {list(
      row("mail", "Pricing options", "Claire Bennett · 8:42 am", "person"),
      row("doc", "Renewal notes", "Bennett · Yesterday", "notes"),
    )}
    {label("Next step")}
    {row("mail", "Review your reply", "Pricing for today’s review", "review")}
  </>,
  ask("Ask a follow-up"),
  key("more", "answer-actions"),
);
detail(
  "answer-actions",
  "Answer options",
  "page-answer",
  <>
    {intro("What changed this week?", "From the Bennett renewal")}
    {list(
      row("copy", "Copy answer"),
      row("chat", "Continue in chat", null, "chat"),
      row("doc", "Open source notes", null, "notes"),
      row("wave", "Read aloud", null, "speaking"),
    )}
    {label("Feedback")}
    {list(
      row("thup", "Helpful", null, "page-answer"),
      row("thdn", "Not helpful", null, "feedback"),
    )}
  </>,
);
section("App views in chat");
detail(
  "view-card",
  "Sales tools",
  "chat",
  <>
    <div className="bubble mine">Which renewals are due this month?</div>
    <p className="answer">Two are due this month. Bennett is first.</p>
    <div className="card">
      {pill("Sales tools", "plug")}
      <h3>October renewals</h3>
      {row("crm", "Bennett", "Oct 16 · $48,000", "deal")}
      {row("crm", "Park", "Oct 23 · $12,000")}
      {actions(btn("Open view", "view", true))}
    </div>
  </>,
  ask("Ask about renewals"),
);
detail(
  "view",
  "October renewals",
  "view-card",
  <>
    {tabs(["List"], ["Summary", "view-summary"])}
    {label("Sales tools", "rec-manage", "Manage")}
    {list(
      row("crm", "Bennett", "Oct 16 · $48,000", "deal"),
      row("crm", "Park", "Oct 23 · $12,000"),
    )}
    {label("Selected · Bennett")}
    {field("Seats", "40")}
    {actions(btn("Review update", "view-approval", true))}
  </>,
  ask("Say what to change"),
);
detail(
  "view-summary",
  "October renewals",
  "view-card",
  <>
    {tabs(["Summary"], ["List", "view"])}
    {intro("2 renewals", "Due before the end of October")}
    <div className="card">
      {worth("$60,000")}
      <h3>Open pipeline</h3>
      {info(["Bennett", "$48,000"], ["Park", "$12,000"])}
    </div>
    {label("Source")}
    {row("plug", "Sales tools", "Updated 3 minutes ago", "view")}
  </>,
  ask("Ask about either deal"),
);
section("View updates");
detail(
  "view-opening",
  "Opening view",
  "view-card",
  <>
    <div className="voiceStage">
      <Orb size={82} state="working" />
      <h2>Opening Sales tools</h2>
      <p>Fetching the latest renewals.</p>
    </div>
    {row("chat", "Back to your question", "October renewals", "view-card")}
  </>,
  actions(btn("Close", "view-card")),
);
detail(
  "view-stale",
  "Out of date",
  "view-card",
  <>
    {pill("Out of date", "clock")}
    {intro(
      "The list changed",
      "Sales tools has a newer version. Open it before changing the seat count.",
    )}
    {label("Last seen · 9:32 am")}
    {list(row("crm", "Bennett", "35 seats · $42,000"), row("crm", "Park", "10 seats · $12,000"))}
  </>,
  actions(btn("Show newest", "view", true)),
);
detail(
  "view-failed",
  "Couldn’t open view",
  "view-card",
  <>
    {success(
      "alert",
      "Sales tools didn’t answer",
      "Nothing changed. Try again or check the connection.",
    )}
    {list(
      row("plug", "Sales tools", "Manage connection", "rec-manage"),
      row("chat", "Open the conversation", null, "view-card"),
    )}
  </>,
  actions(btn("Try again", "view-opening", true)),
);
section("Actions from views");
detail(
  "view-approval",
  "From Sales tools",
  "view",
  <>
    {pill("Waiting for your yes")}
    {intro("Update Bennett?", "Check what will change before you send.")}
    <div className="card">
      {info(["Seats", "35 to 40"], ["Amount", "$42,000 to $48,000"], ["Stage", "Negotiation"])}
    </div>
    {label("Requested by")}
    {row("plug", "Sales tools", "October renewals", "view")}
  </>,
  actions(btn("Decline", "view-decline"), btn("Update", "view-sent", true)),
);
detail(
  "view-decline",
  "Declined",
  "view-card",
  <>
    {success("x", "No changes made", "Bennett still has 35 seats.")}
    {label("Where you left off")}
    {row("plug", "Sales tools", "October renewals", "view")}
  </>,
  actions(btn("Return to chat", "view-card", true)),
);
detail(
  "view-sent",
  "Updated",
  "view-card",
  <>
    {success("check", "Seat count updated", "Sales tools confirmed the change at 9:41 am.")}
    {list(
      row("crm", "Bennett renewal", "40 seats · $48,000", "deal"),
      row("layers", "Change history", "See the receipt", "activity"),
    )}
  </>,
  actions(btn("Return to chat", "view-card"), btn("Open view", "view", true)),
);
