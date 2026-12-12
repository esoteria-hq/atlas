import { encode } from "uqr";
import {
  actions,
  avatar,
  btn,
  detail,
  field,
  I,
  intro,
  label,
  list,
  pill,
  row,
  section,
  success,
  tabs,
  toggle,
} from "./parts";

section("Account and devices");
detail(
  "cfg-profile",
  "Your profile",
  "account",
  <>
    {row(avatar("HK"), "Hannah Kowalski", "hannah@sales.example")}
    {field("Name", "Hannah Kowalski")}
    {label("Signed in on")}
    {list(
      row("phone", "This phone", "Active now", "permissions"),
      row("computer", "Hannah’s MacBook", "Online", "cfg-sessions"),
    )}
    {label("Account")}
    {list(
      row(
        "people",
        "An account for Atlas alone",
        "Self-hosted AI subscriptions",
        "cfg-plan-account",
      ),
      row("out", "Delete my account", "Continue in the browser", "cfg-delete-account"),
    )}
  </>,
  actions(btn("Cancel", "account"), btn("Save", "account", true)),
);
detail(
  "cfg-signout",
  "Sign out",
  "account",
  <>
    {success(
      "lock",
      "Sign out of Atlas?",
      "This phone will sign out. Your other devices stay signed in and your data stays with Atlas.",
    )}
    {row(avatar("HK"), "Hannah Kowalski", "hannah@sales.example")}
  </>,
  actions(btn("Stay signed in", "account"), btn("Sign out", "signedout", true)),
);
detail(
  "cfg-plan-account",
  "AI account",
  "cfg-profile",
  <>
    {pill("Manage on Mac", "computer")}
    {intro(
      "An account for Atlas alone",
      "Use a separate subscription for Atlas without changing the account you use in your terminal.",
    )}
    {label("ChatGPT through Codex")}
    {list(row("people", "hannah@sales.example", "Current account"))}
    <div className="note">On your Mac, open Models and choose Use a different account.</div>
  </>,
  actions(btn("View models", "cfg-models", true)),
);

section("Plan and payment");
detail(
  "cfg-billing",
  "Billing",
  "settings",
  <>
    {label("Your plan")}
    {list(row("globe", "Atlas Cloud", "Monthly · Renews November 1"))}
    {label("Payment method")}
    {list(row("card", "Visa ending 4242", "Change payment method", "cfg-card"))}
    {label("Invoices")}
    {list(
      row("doc", "October 1", "$20 · Paid", null, <I n="out" />),
      row("doc", "September 1", "$20 · Paid", null, <I n="out" />),
    )}
    {label("Manage")}
    {row("minus", "Cancel plan", "Keep access through October 31", "cfg-cancel")}
  </>,
);
detail(
  "cfg-card",
  "Payment method",
  "cfg-billing",
  <>
    {pill("Payment due", "alert", true)}
    {intro(
      "Update your card",
      "Saving will retry the outstanding payment. Stripe handles the card details.",
    )}
    <div className="card">
      {field("Card number", "••••  ••••  ••••  ••••")}
      {field("Expiration", "MM / YY")}
      {field("Security code", "•••")}
    </div>
  </>,
  actions(btn("Cancel", "cfg-billing"), btn("Save card", "cfg-billing", true)),
);
detail(
  "cfg-cancel",
  "Cancel plan",
  "cfg-billing",
  <>
    {intro("Cancel your plan?", "Atlas will keep working through October 31.")}
    {label("Reason")}
    {list(
      row(null, "Too expensive"),
      row(null, "Not using it enough", null, null, <I n="check" />),
      row(null, "Missing something I need"),
      row(null, "Switching to another tool"),
      row(null, "Other"),
    )}
  </>,
  actions(btn("Keep plan", "cfg-billing"), btn("Cancel plan", "cfg-cancelled", true)),
);

section("Plan changes");
detail(
  "cfg-cancelled",
  "Your plan",
  "cfg-billing",
  <>
    {success(
      "cal",
      "Plan cancelled",
      "Your Atlas Cloud plan ends October 31. Turn renewal back on to keep your plan.",
    )}
    {row("card", "Visa ending 4242", "No upcoming charge")}
  </>,
  actions(btn("Done", "settings"), btn("Keep my plan", "cfg-billing", true)),
);
detail(
  "cfg-delete-account",
  "Delete account",
  "cfg-profile",
  <>
    {intro(
      "Continue in your browser",
      "Review the deletion details for your Atlas Cloud account before confirming.",
    )}
    {row(avatar("HK"), "Hannah Kowalski", "hannah@sales.example")}
    {label("Before you go")}
    {list(
      row("download", "Export your data", null, "cfg-export"),
      row("trash", "Only clear Atlas memory and chats", "Review what gets deleted", "cfg-forget"),
    )}
  </>,
  actions(btn("Cancel", "cfg-profile"), btn("Open browser", null, true, "out")),
);
detail(
  "cfg-feedback",
  "Tell us",
  "feedback",
  <>
    {success("check", "Feedback sent", "Thanks for telling us what happened.")}
    {row("pen", "Send another note", null, "feedback")}
  </>,
  actions(btn("Done", "settings", true)),
);

const link = "https://atlas.example/i/sales";
const qr = encode(link, { ecc: "M", border: 4 });
section("Sharing Atlas");
detail(
  "cfg-invite",
  "Invite",
  "settings",
  <>
    {intro("Invite someone", "Share your link or let someone scan the code on your phone.")}
    <div style={{ textAlign: "center" }}>
      <svg
        role="img"
        aria-label="Sample invite link"
        width="172"
        height="172"
        viewBox={`0 0 ${qr.size} ${qr.size}`}
        shapeRendering="crispEdges"
      >
        <rect width={qr.size} height={qr.size} fill="white" />
        <path
          fill="black"
          d={qr.data
            .map((line, y) => line.map((on, x) => (on ? `M${x} ${y}h1v1h-1z` : "")).join(""))
            .join("")}
        />
      </svg>
    </div>
    {list(
      row("link", "atlas.example/i/sales", null, null, <I n="copy" />),
      row("people", "Who joined", "2 people", "cfg-joined"),
    )}
  </>,
  actions(btn("Share invite", "cfg-share", true, "upload")),
);
detail(
  "cfg-share",
  "Share invite",
  "cfg-invite",
  <>
    {intro("Your invite link", "Choose how to share your Atlas invite.")}
    {list(
      row("copy", "Copy link", "atlas.example/i/sales", "cfg-invite"),
      row("mail", "Email the link to yourself", "hannah@sales.example", "cfg-invite"),
      row("upload", "Share using another app", null, "cfg-invite"),
    )}
  </>,
);
detail(
  "cfg-joined",
  "Who joined",
  "cfg-invite",
  <>
    {intro("2 people joined", "People who used your invitation to join Atlas.")}
    {label("This month")}
    {list(
      row(avatar("DP"), "David Park", "October 9"),
      row(avatar("SP"), "Samir Patel", "October 4"),
    )}
  </>,
  actions(btn("Share invite", "cfg-share", true)),
);

section("Coding harnesses");
detail(
  "cfg-harness",
  "Add harness",
  "coding",
  <>
    {field("Name", "Goose")}
    {field("ID", "goose")}
    {field("Command", "goose")}
    {field("Arguments", "run")}
    {field("State folders", "~/.config/goose")}
    {field("Default model · Optional", "")}
  </>,
  actions(btn("Cancel", "coding"), btn("Add harness", "cfg-run", true)),
);
detail(
  "cfg-run",
  "Coding",
  "coding",
  <>
    {label("Default run location")}
    {tabs(["Cloud"], ["Local"])}
    {label("Default harness")}
    {list(
      row("term", "Atlas’s coding agent", "Ready", null, <I n="check" />),
      row("eng", "Goose", "Custom harness", "cfg-remove-harness"),
    )}
    {label("Access")}
    {row("eng", "GitHub repositories", null, "cfg-repos")}
  </>,
  actions(btn("Save", "coding", true)),
);
detail(
  "cfg-remove-harness",
  "Remove harness",
  "cfg-run",
  <>
    {success(
      "term",
      "Remove Goose?",
      "Goose will no longer be available as a coding harness in Atlas.",
    )}
    {row("eng", "Goose", "Custom harness")}
  </>,
  actions(btn("Keep it", "cfg-run"), btn("Remove", "coding", true)),
);

section("Personal skills");
detail(
  "cfg-skills",
  "Installed skills",
  "skills",
  <>
    {field("Filter skills", "Meeting")}
    {tabs(["Personal"], ["All", "skills"], ["Built-in", "skills"], ["Off", "cfg-skills-off"])}
    {label("1 result")}
    {row("book", "Meeting prep", "Enabled · Personal", "cfg-skill")}
  </>,
  actions(btn("Import skill", "cfg-import-skill", true, "plus")),
);
detail(
  "cfg-skill",
  "Meeting prep",
  "cfg-skills",
  <>
    {pill("Personal", "book")}
    {intro("Meeting prep", "Prepare a short brief for customer meetings.")}
    {list(toggle("Enabled"))}
    {label("Instructions")}
    <div className="card">
      <p>
        Review the last customer conversation. List decisions still open and the next step for each
        person.
      </p>
    </div>
    {row("trash", "Remove skill", null, "cfg-remove-skill")}
  </>,
);
detail(
  "cfg-import-skill",
  "Import skill",
  "skills",
  <>
    {intro("Add a personal skill", "Review the instructions before importing.")}
    {field(
      "SKILL.md content",
      "---\nname: meeting-prep\ndescription: Prepare a short brief for customer meetings.\n---\nReview the last customer conversation. List decisions still open and the next step for each person.",
      9,
    )}
  </>,
  actions(btn("Cancel", "skills"), btn("Import", "cfg-skill", true)),
);

section("Manage skills and search");
detail(
  "cfg-remove-skill",
  "Remove skill",
  "cfg-skill",
  <>
    {success(
      "trash",
      "Remove Meeting prep?",
      "This removes the personal skill from your profile. Built-in skills stay available.",
    )}
  </>,
  actions(btn("Keep", "cfg-skill"), btn("Remove", "skills", true)),
);
detail(
  "cfg-skills-off",
  "Installed skills",
  "cfg-skills",
  <>
    {field("Filter skills", "Meeting")}
    {tabs(["Off"], ["All", "skills"], ["Personal", "cfg-skills"])}
    {success(
      "search",
      "No matching skills",
      "Try a different search or show all installed skills.",
    )}
  </>,
  actions(btn("Show all", "skills", true)),
);
detail(
  "cfg-search",
  "Web search",
  "websearch",
  <>
    {label("Search providers")}
    {list(
      row("browser", "DuckDuckGo", "Search in Atlas’s browser", null, <I n="check" />),
      row("globe", "Tavily", "Search and page reading", "cfg-search-key"),
    )}
    {label("Troubleshooting")}
    {row("alert", "Browser unavailable", "Review cloud alternatives", "cfg-search-test")}
  </>,
);

section("Search provider key");
detail(
  "cfg-search-key",
  "Tavily",
  "cfg-search",
  <>
    {intro(
      "Search and page reading",
      "Atlas tests your key before saving it and switching providers.",
    )}
    {field("API key", "")}
  </>,
  actions(btn("Cancel", "cfg-search"), btn("Save", "cfg-search-test", true)),
);
detail(
  "cfg-search-test",
  "Search provider",
  "cfg-search",
  <>
    {pill("In use", "check")}
    {intro(
      "Tavily",
      "Atlas’s browser isn’t set up on this computer. Your cloud provider can still search and read pages.",
    )}
    {list(
      row("key", "Test key", "Last check succeeded", "cfg-search-test"),
      row("pen", "Replace key", null, "cfg-search-key"),
      row("trash", "Remove key", null, "cfg-search-remove"),
    )}
  </>,
);
detail(
  "cfg-search-remove",
  "Remove key",
  "cfg-search-test",
  <>
    {success(
      "key",
      "Remove the Tavily key?",
      "Choose another provider or set up Atlas’s browser to keep searching the web.",
    )}
  </>,
  actions(btn("Keep", "cfg-search-test"), btn("Remove", "cfg-search", true)),
);

section("Signed-in devices");
detail(
  "cfg-sessions",
  "Signed in on",
  "cfg-profile",
  <>
    {label("Atlas Cloud")}
    {list(
      row("phone", "This phone", "In use now", null, <I n="check" />),
      row("computer", "Hannah’s MacBook", "In use now · Sign out", "cfg-other-signout"),
    )}
    {label("Self-hosted")}
    {row("key", "Shared sign-in key", "Review affected devices", "cfg-shared-signout")}
    {label("Connections")}
    {row("computer", "Saved computers", null, "cfg-hosts")}
  </>,
);
detail(
  "cfg-other-signout",
  "Sign out device",
  "cfg-sessions",
  <>
    {success(
      "computer",
      "Sign out Hannah’s MacBook?",
      "Atlas will stop working on the Mac until you sign in there again. Your data stays.",
    )}
    {row("phone", "This phone", "Stays signed in")}
  </>,
  actions(btn("Keep signed in", "cfg-sessions"), btn("Sign out", "account", true)),
);
detail(
  "cfg-shared-signout",
  "Self-hosted Atlas",
  "cfg-sessions",
  <>
    {pill("Shared key", "alert", true)}
    {intro(
      "Sign out everywhere?",
      "Every window using this key stops at once, including Atlas on Hannah’s MacBook and this phone.",
    )}
    <div className="card">
      <h3>On this phone</h3>
      <p>
        Atlas clears local drafts, cached pages and logs. Recordings that can’t be sent will be
        deleted.
      </p>
    </div>
    <div className="note">
      Chats, memory and connections stay on your Atlas. To return, run atlas connect on Hannah’s
      MacBook and paste the new code here.
    </div>
  </>,
  actions(btn("Cancel", "cfg-sessions"), btn("Sign out", "signedout", true)),
);
