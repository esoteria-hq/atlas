import type { IconName } from "../../src/renderer/components/icon";
import {
  type Content,
  I,
  actions,
  avatar,
  blocker,
  btn,
  detail,
  field,
  info,
  intro,
  key,
  label,
  list,
  pill,
  row,
  section,
  success,
  tabs,
  worth,
} from "./parts";
section("Inside Needs you");
const queue = (title: string) =>
  tabs([title], ["All 6", "needs"], ["Set aside", "aside"], ["Done", "done"]);
detail(
  "blockers",
  "Stopping Atlas",
  "needs",
  <>
    {queue("Stopping 1")}
    {label("Waiting since 9:20 am")}
    {blocker}
    {label("Affected work")}
    {list(
      row("crm", "Bennett renewal", "Negotiation · $48,000", "deal"),
      row("repeat", "Deal updates", "Runs after every call", "routine"),
    )}
  </>,
);
detail(
  "questions",
  "Questions",
  "needs",
  <>
    {queue("Questions 1")}
    {label("Q4 territory research", "task", "Task")}
    <div className="card">
      {pill("Step 3 of 4")}
      <h3>Which region should I use?</h3>
      <p>Your plan and account list cover different regions.</p>
      {actions(btn("Later", "later"), btn("Answer", "question", true))}
    </div>
    {label("Already answered")}
    {row("check", "Use the Q4 sales plan", "Today at 9:23 am", "documents")}
  </>,
);
detail(
  "approvals",
  "Approvals",
  "needs",
  <>
    {queue("Approvals 4")}
    {label("Gmail · 2", "batch", "Review together")}
    {list(
      row(avatar("CB"), "Pricing for today’s review", "Claire Bennett", "review"),
      row(avatar("BA"), "Pilot dates", "Ben Alvarez", "second"),
    )}
    {label("Calendar")}
    {list(row("cal", "Invite Claire", "Tomorrow · 9:00 am", "invite"))}
    {label("HubSpot")}
    {list(row("crm", "Update the Bennett deal", "40 seats · $48,000", "crm-update"))}
  </>,
);
section("Working with a group");
detail(
  "batch",
  "Review together",
  "approvals",
  <>
    {intro("2 messages", "Review each recipient before sending the group.")}
    {label("Selected · 2 of 2")}
    {list(
      row("check", "Claire Bennett", "Pricing for today’s review", "review"),
      row("check", "Ben Alvarez", "Pilot dates", "second"),
    )}
    {label("Sending account")}
    {row("mail", "Gmail", "hannah@sales.example")}
    <div className="note">Each person will receive a separate email.</div>
  </>,
  actions(btn("Set aside", "later"), btn("Review 2", "batch-check", true)),
);
detail(
  "batch-check",
  "Send both?",
  "batch",
  <>
    {intro("Last check", "2 messages from hannah@sales.example")}
    <div className="card">
      <small>To Claire Bennett</small>
      <h3>Pricing for today’s review</h3>
      <p>Can we use the first ten minutes today to confirm the seat count?</p>
      {actions(btn("Read full email", "review"))}
    </div>
    <div className="card">
      <small>To Ben Alvarez</small>
      <h3>Pilot dates</h3>
      <p>Would either Tuesday or Thursday work for a pilot kickoff?</p>
      {actions(btn("Read full email", "second"))}
    </div>
  </>,
  actions(btn("Back", "batch"), btn("Send both", null, true)),
);
detail(
  "partial",
  "1 of 2 sent",
  "batch",
  <>
    {pill("Needs attention", "alert", true)}
    {intro(
      "Ben’s email didn’t send",
      "Gmail rejected the recipient address. Claire’s message went through.",
    )}
    {label("Needs a correction")}
    {list(row("mail", "Ben Alvarez", "Check the address", "second"))}
    {label("Sent")}
    {list(row("check", "Claire Bennett", "9:41 am · See receipt", "receipt"))}
  </>,
  actions(btn("Later", "later"), btn("Review email", "second", true)),
);
section("Changes to a draft");
detail(
  "options",
  "Draft options",
  "review",
  <>
    {intro("Pricing for today’s review", "To Claire Bennett")}
    {label("Draft")}
    {list(
      row("pen", "Edit message", null, "edit"),
      row("chat", "Ask Atlas to revise", null, "revise"),
      row("clip", "Review attachment", "Price options.pdf", "files-review"),
      row("eye", "Why this draft?", null, "why"),
    )}
    {label("Decision", "draft-mode", "Needs approval")}
    {list(row("clock", "Set aside", null, "later"), row("trash", "Dismiss", null, "dismiss"))}
  </>,
);
detail(
  "revise",
  "Ask for changes",
  "review",
  <>
    {row("mail", "Pricing for today’s review", "Claire Bennett", "review")}
    {label("Original")}
    <div className="note">Can we use the first ten minutes today to confirm the seat count?</div>
    {label("What should change?")}
    {field(
      "Instructions",
      "Include the seat count Claire confirmed. Keep the question about pricing.",
      4,
    )}
  </>,
  actions(btn("Cancel", "review"), btn("Revise", "revised", true)),
);
detail(
  "revised",
  "Revised email",
  "revise",
  <>
    {pill("2 changes", "pen")}
    {intro("Pricing for 40 seats", "To Claire Bennett")}
    <div className="card">
      <small>Subject changed</small>
      <p>
        <s>Pricing for today’s review</s>
      </p>
      <h3>Pricing for 40 seats</h3>
      <small className="rule">Message changed</small>
      <p>Hi Claire,</p>
      <p>
        Thanks for confirming 40 seats. Can we use the first ten minutes today to go over both
        pricing options?
      </p>
      <p>Hannah</p>
    </div>
    {row("mail", "Seat count confirmed", "Today at 8:42 am", "person")}
  </>,
  actions(btn("Revise", "revise"), btn("Send", null, true)),
);
section("Context and dismissal");
detail(
  "files-review",
  "Attachments",
  "options",
  <>
    {intro("One attachment", "Claire will receive this file with your email.")}
    <div className="card">
      {row("file", "Price options.pdf", "2 pages · 84 KB", "documents")}
      <div className="rule">
        {info(["Seats", "40"], ["Annual", "$48,000"], ["Monthly", "$4,200"])}
      </div>
    </div>
    {label("Source")}
    {row("folder", "Bennett / Pricing", "Updated yesterday", "documents")}
  </>,
  actions(btn("Remove", "review"), btn("Keep file", "review", true)),
);
detail(
  "why",
  "Why this draft?",
  "options",
  <>
    {intro(
      "Claire asked for pricing",
      "The board needs both options before Friday. Your calendar shows a call in 49 minutes.",
    )}
    {label("Evidence")}
    {list(
      row("mail", "Pricing options", "Claire Bennett · 8:42 am", "person"),
      row("cal", "Bennett renewal", "Today at 10:30 am", "meeting"),
    )}
    {label("Value at stake")}
    <div className="card">
      {worth("$48,000")}
      <p>Open renewal amount from HubSpot. This is still an estimate.</p>
      {row("crm", "View the deal", null, "deal")}
    </div>
  </>,
  actions(btn("Back to draft", "review", true)),
);
detail(
  "dismiss",
  "Dismissed",
  "needs",
  <>
    {success("inbox", "Draft dismissed", "Nothing was sent.")}
    {label("Tell Atlas why · Optional")}
    {list(
      row("thdn", "Not useful", null, "needs"),
      row("check", "Already handled", null, "needs"),
      row("clock", "Wrong time", null, "needs"),
      row("stop", "Stop bringing these", null, "brings"),
    )}
  </>,
  actions(btn("Undo", "review", false, "undo"), btn("Done", "needs", true)),
);
function approval(
  id: string,
  title: string,
  icon: IconName,
  source: string,
  heading: string,
  body: Content,
  action: string,
  next?: string,
  secondary?: Content,
) {
  detail(
    id,
    title,
    "approvals",
    <div className="approval">
      <div className="spread">
        <small className="flex">
          <I n={icon} />
          {source}
        </small>
        {pill("Needs approval")}
      </div>
      {intro(heading)}
      {body}
    </div>,
    actions(btn("Not now", "later"), secondary, btn(action, next, true)),
    key("more", "decision-options", "Decision options"),
  );
}
const inset = (content: Content) => <div className="card">{content}</div>;
const change = (a: string, b: string) => (
  <div className="reviewDiff">
    <div>
      <small>Before</small>
      {a}
    </div>
    <I n="right" />
    <div>
      <small>After</small>
      {b}
    </div>
  </div>
);
section("Messages and notes");
approval(
  "post",
  "Post to Slack",
  "slack",
  "Slack",
  "Update the deals channel",
  <>
    {inset(
      <>
        {info(["Channel", "#deals · 16 members"], ["As", "Hannah Kowalski"])}
        <p className="rule">Claire confirmed 40 seats. I’ll share pricing after our 10:30 call.</p>
      </>,
    )}
    {label("Linked deal")}
    {row("crm", "Bennett renewal", "Negotiation · $48,000", "deal")}
  </>,
  "Post",
  undefined,
  btn("Edit", "post-edit"),
);
approval(
  "note-add",
  "Append a note",
  "book",
  "Notes",
  "Add to meeting notes",
  <>
    {row("doc", "Bennett renewal", "Sales / Customer calls", "notes")}
    {label("Text to add")}
    {inset(
      <>
        <b>Tuesday · 10:30 am</b>
        <p>
          Claire confirmed 40 seats. Send both pricing options before the board meeting on Friday.
        </p>
      </>,
    )}
    <p>Existing notes will stay in place.</p>
  </>,
  "Append",
  undefined,
  btn("Edit", "note-edit"),
);
approval(
  "text",
  "Send a text",
  "chat",
  "Messages",
  "Text Claire Bennett",
  <>
    {row(avatar("CB"), "Claire Bennett", "Mobile · Ending in 0124", "person")}
    <div className="bubble mine">
      I’m on the call now. Would you like me to send the link again?
    </div>
    {label("Sending from")}
    {row("computer", "Hannah’s MacBook", "Messages · iMessage", "where")}
  </>,
  "Send",
  undefined,
  btn("Edit", "text-edit"),
);
section("In-place editing");
for (const [id, title, context, body] of [
  [
    "post",
    "Edit post",
    "#deals · 16 members",
    "Claire confirmed 40 seats. I’ll share pricing after our 10:30 call.",
  ],
  [
    "note-add",
    "Edit note",
    "Bennett renewal · Customer calls",
    "Claire confirmed 40 seats. Send both pricing options before the board meeting on Friday.",
  ],
  [
    "text",
    "Edit text",
    "Claire Bennett · Mobile",
    "I’m on the call now. Would you like me to send the link again?",
  ],
] as const) {
  detail(
    (id === "note-add" ? "note" : id) + "-edit",
    title,
    id,
    <>
      {intro(context)}
      {field("Text", body, 6)}
      {row("clip", "Add a file", "Choose from Documents", "documents")}
    </>,
    actions(btn("Cancel", id), btn("Review", id, true)),
  );
}
section("Requests from apps");
approval(
  "browser-send",
  "Submit a form",
  "browser",
  "Browser",
  "Submit the supplier inquiry?",
  <>
    {inset(
      <>
        <small className="flex">
          <I n="lock" />
          portal.bennett.example
        </small>
        <p className="rule">Request a revised quote for 40 seats by Friday.</p>
      </>,
    )}
    {label("Information shared")}
    {list(
      row("people", "Hannah Kowalski", "hannah@sales.example"),
      row("clip", "Order form.pdf", "2 pages", "documents"),
    )}
  </>,
  "Submit",
);
approval(
  "crm-update",
  "Update a deal",
  "crm",
  "HubSpot",
  "Change the seat count",
  <>
    {row("crm", "Bennett renewal", "Stage · Negotiation", "deal")}
    {label("Seats")}
    {change("35", "40")}
    {label("Annual amount")}
    {change("$42,000", "$48,000")}
    {label("Source")}
    {row("mail", "Claire confirmed 40 seats", "Today at 8:42 am", "person")}
  </>,
  "Update",
);
approval(
  "policy",
  "Paused by a rule",
  "shield",
  "Auto-review",
  "Add a contact to HubSpot?",
  <>
    {inset(
      info(["Name", "David Park"], ["Source", "Meeting guests"], ["Owner", "Hannah Kowalski"]),
    )}
    {label("Why Atlas paused")}
    {row("shield", "Ask before adding contacts", "Your rule · Auto-review", "rules")}
    {row("repeat", "Always allow this action", "Review the rule first", "rule-change")}
  </>,
  "Allow once",
  undefined,
  btn("Deny", "needs"),
);
section("Connected accounts");
approval(
  "google-call",
  "Google request",
  "folder",
  "Google Drive",
  "Share a spreadsheet",
  <>
    {inset(
      info(
        ["Account", "hannah@sales.example"],
        ["File", "Q4 sales plan"],
        ["With", "claire@bennett.example"],
        ["Access", "View only"],
      ),
    )}
    {label("Request details")}
    {row("eng", "POST · permissions", "role = reader · type = user")}
  </>,
  "Share",
);
approval(
  "microsoft-call",
  "Microsoft request",
  "doc",
  "OneDrive",
  "Create a shared folder",
  <>
    {inset(
      info(
        ["Account", "hannah@sales.example"],
        ["Location", "Sales / Renewals"],
        ["Name", "Bennett"],
        ["Access", "Inherit from Renewals"],
      ),
    )}
    {label("Request details")}
    {row("eng", "POST · drive/items/children", "Conflict behavior · Fail")}
  </>,
  "Create",
);
approval(
  "tool-request",
  "Tool request",
  "plug",
  "Custom MCP",
  "Read customer notes",
  <>
    {inset(
      info(
        ["Server", "Sales tools"],
        ["Tool", "search_notes"],
        ["Query", "Bennett"],
        ["Limit", "5 results"],
      ),
    )}
    {label("What leaves Atlas")}
    <p>The connected server receives the account name and search limit.</p>
    {row("plug", "Manage tools", null, "tools")}
  </>,
  "Allow once",
);
section("Computer approvals");
approval(
  "tool-action",
  "Tool action",
  "eng",
  "GitHub",
  "Create an issue",
  <>
    {inset(
      info(
        ["Project", "sales / portal"],
        ["Tool", "create_issue"],
        ["Title", "Update the quote form"],
        ["Body", "Show monthly and annual totals beside each other."],
      ),
    )}
    {label("Visibility")}
    {row("people", "Project members", "They may receive a notification.")}
  </>,
  "Create issue",
);
approval(
  "mac-app",
  "Use a Mac app",
  "computer",
  "Hannah’s MacBook",
  "Read a Numbers sheet",
  <>
    {inset(
      <>
        {row("grid", "Numbers", "Q4 sales plan")}
        {row("eye", "Read selected cells", "Compare the two pricing options")}
      </>,
    )}
    {label("Duration")}
    <p>Access ends when this request finishes. Manage local app access on your Mac.</p>
  </>,
  "Allow once",
);
approval(
  "lease",
  "Screen control",
  "computer",
  "Hannah’s MacBook",
  "Use your Mac screen?",
  <>
    {inset(
      <>
        <b>Find the latest order form</b>
        <p>Atlas can see the screen and use the mouse and keyboard during this task.</p>
      </>,
    )}
    {label("How to stop")}
    {list(row("hand", "Move the mouse on your Mac"), row("stop", "Press Stop while Atlas works"))}
  </>,
  "Allow",
  "controlling",
);
section("Learning from decisions");
approval(
  "rule-change",
  "Add a rule",
  "shield",
  "Auto-review",
  "Allow this in future?",
  <>
    {label("Always allow")}
    {inset("Add meeting guests as contacts in HubSpot.")}
    {label("Applies to")}
    {row("crm", "HubSpot", "Create contacts only")}
    <div className="note">
      Atlas could do this again without asking. You can remove this rule in Auto-review.
    </div>
  </>,
  "Add rule",
  "rules",
);
approval(
  "save-skill",
  "Save a skill",
  "book",
  "Skills",
  "Remember the renewal brief",
  <>
    {inset(
      <>
        <b>Renewal brief</b>
        <p>1. Pull the latest seat count.</p>
        <p>2. List monthly and annual pricing.</p>
        <p>3. Name the next decision and owner.</p>
      </>,
    )}
    {label("Based on")}
    {row("doc", "Bennett brief", "Edited today", "brief")}
  </>,
  "Save skill",
  "skills",
);
approval(
  "lesson",
  "What Atlas brings",
  "eye",
  "Lesson",
  "Still want pilot reminders?",
  <>
    {inset(
      <>
        <small>Remove from Watching</small>
        <h3>Pilot kickoff dates</h3>
        <p>You’ve dismissed the last three reminders.</p>
      </>,
    )}
    {label("Other reminders")}
    {row("bell", "Renewal dates", "Unchanged", "brings")}
  </>,
  "Remove",
  "brings",
  btn("Keep", "needs"),
);
section("Credits and campaigns");
approval(
  "spend",
  "Use credits",
  "people",
  "Prospecting",
  "Find 20 work emails",
  <>
    {row("list", "Northeast pilots", "24 people · 4 already have emails", "job-fill")}
    {label("How many?")}
    <div className="spread">
      {key("minus", null, "Fewer")}
      <h2>20 of 20</h2>
      {key("plus", null, "More")}
    </div>
    {inset(
      info(["Cost", "About 20 credits"], ["Balance", "36 credits"], ["After", "About 16 credits"]),
    )}
  </>,
  "Use 20 credits",
);
approval(
  "app-cost",
  "App credits",
  "plug",
  "Sales tools",
  "Enrich the pilot list",
  <>
    {inset(
      info(
        ["Action", "Find job titles"],
        ["List", "Northeast pilots"],
        ["Rows", "24 people"],
        ["Cost", "Up to 24 credits"],
      ),
    )}
    {label("Balance unavailable")}
    <small>Check your balance in the connected app before going ahead.</small>
    {row("out", "Review connected app", null, "connectors")}
  </>,
  "Run once",
);
approval(
  "launch",
  "Launch campaign",
  "mail",
  "Instantly",
  "Start the pilot sequence?",
  <>
    {inset(
      info(
        ["People", "18 recipients"],
        ["From", "hannah@sales.example"],
        ["Days", "Monday to Friday"],
        ["Limit", "6 emails per day"],
      ),
    )}
    {label("Sequence")}
    {list(
      row("mail", "Pilot kickoff", "Day 1 · Personal introduction", "second"),
      row("clock", "Follow up", "Day 4 · Only if no reply", "job-sequence"),
    )}
  </>,
  "Launch",
);
section("Launch and payment");
approval(
  "app-launch",
  "Start outreach",
  "marketing",
  "Connected app",
  "Start the renewal sequence",
  <>
    {inset(
      info(
        ["Audience", "October renewals"],
        ["People", "6 contacts"],
        ["Starts", "Tomorrow at 9:00 am"],
        ["Stops", "When a customer replies"],
      ),
    )}
    {label("Review")}
    {row("people", "6 recipients", "See the saved list", "job-lists")}
  </>,
  "Start",
);
approval(
  "finance-write",
  "Update invoice",
  "finance",
  "Accounting",
  "Correct the due date",
  <>
    {inset(info(["Invoice", "Bennett · 1048"], ["Amount", "$4,000"], ["Status", "Open"]))}
    {label("Due date")}
    {change("Oct 10", "Oct 17")}
    {label("Source")}
    {row("mail", "Payment terms", "Claire Bennett · Yesterday", "person")}
  </>,
  "Update",
);
approval(
  "buy",
  "Confirm purchase",
  "card",
  "Checkout",
  "Buy meeting supplies",
  <>
    {inset(
      info(
        ["Item", "10 notebooks"],
        ["Subtotal", "$80.00"],
        ["Delivery", "$6.00"],
        ["Total", "$86.00"],
      ),
    )}
    {label("Payment")}
    {list(row("card", "Card ending in 0421", "One payment", "pay-choice"))}
    <p>Approving charges this card immediately.</p>
  </>,
  "Confirm payment",
);
section("Wallet and limits");
detail(
  "pay-choice",
  "Payment method",
  "buy",
  <>
    {intro("Meeting supplies", "One payment for 10 notebooks")}
    {list(
      row("card", "Card ending in 0421", "Selected", "buy", pill("Default")),
      row("lock", "Wallet", "Review before paying", "wallet"),
    )}
    {label("Other methods")}
    {row("chat", "Ask Atlas to pay another way", null, "compose")}
  </>,
);
approval(
  "wallet",
  "Wallet payment",
  "lock",
  "Wallet",
  "Pay for meeting supplies",
  <>
    {inset(
      info(
        ["Quantity", "10 notebooks"],
        ["Items", "$80.00"],
        ["Delivery", "$6.00"],
        ["Total", "$86.00"],
      ),
    )}
    {label("Pay with")}
    {row("lock", "Wallet", "Change payment method", "pay-choice")}
    <p>Check the amount before you pay.</p>
  </>,
  "Confirm payment",
);
detail(
  "over",
  "Not enough credits",
  "spend",
  <>
    {pill("Over balance", "alert", true)}
    {intro(
      "Choose fewer people",
      "You have 12 credits. Looking up 20 work emails takes about 20 credits.",
    )}
    {field("People", "20")}
    {inset(info(["Available", "12 credits"], ["Needed", "20 credits"], ["Short", "8 credits"]))}
  </>,
  actions(btn("Cancel", "needs"), btn("Change count", "spend", true)),
);
