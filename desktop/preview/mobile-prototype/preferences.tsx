import { RecentReminders } from "./decision-controls";
import type { IconName } from "../../src/renderer/components/icon";
import { Orb } from "./orb";
import { AppearancePicker, Lockup } from "./appearance";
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
  search,
  section,
  page,
  detail,
  intro,
  field,
  success,
  slot,
  toggle,
  provider,
} from "./parts";
section("Settings");
const settings = (...items: [IconName, string, string][]) =>
  list(...items.map(([i, title, id]) => row(i, title, null, id)));
detail(
  "settings",
  "Settings",
  "more",
  <>
    {row(avatar("HK"), "Hannah Kowalski", "hannah@sales.example", "account")}
    {label("General")}
    {settings(
      ["people", "Account", "account"],
      ["shield", "Auto-review", "rules"],
      ["bell", "What Atlas brings", "brings"],
      ["card", "Billing", "billing"],
      ["link", "Invite", "refer"],
    )}
    {label("AI & Tools")}
    {settings(
      ["bolt", "Models", "cfg-overview"],
      ["term", "Coding", "coding"],
      ["book", "Skills", "skills"],
    )}
    {label("Security")}
    {settings(
      ["stop", "Safety & spend", "safety"],
      ["lock", "Vault", "vault"],
      ["eye", "Privacy", "privacy"],
    )}
    {label("System")}
    {settings(
      ["computer", "Where Atlas runs", "where"],
      ["mic", "Phone permissions", "permissions"],
      ["pen", "Tell us", "feedback"],
    )}
  </>,
  null,
  key("more", "devices", "System and security"),
);
const setting = (id: string, title: string, body: Content, dock?: Content) =>
  detail(id, title, "settings", body, dock);
setting(
  "account",
  "Account",
  <>
    {row(avatar("HK"), "Hannah Kowalski", "hannah@sales.example", "cfg-profile")}
    {label("Appearance")}
    <AppearancePicker />
    {label("Notifications")}
    {list(toggle("Needs you"), toggle("Meeting reminders"), toggle("Routine results", false))}
    {label("Devices")}
    {list(
      row("phone", "This phone", "Active now", "permissions"),
      row("computer", "Hannah’s MacBook", "Connected", "where"),
    )}
  </>,
  actions(btn("Sign out", "cfg-signout")),
);
setting(
  "rules",
  "Auto-review",
  <>
    {intro("Rules", "Tell Atlas when it can act and when it should ask first.")}
    {field("New rule", "Ask before inviting external guests.")}
    {actions(btn("Allow"), btn("Ask first", null, true))}
    {label("Your rules", "cfg-reach")}
    {list(
      row("shield", "Email a customer", "Ask first"),
      row("check", "Update deal notes", "Allow"),
    )}
    {label("Texts", "cfg-texts")}
    {list(toggle("Text anyone without asking", false))}
    <p>
      <small>Manage access to Mac apps and local files on your Mac.</small>
    </p>
  </>,
  actions(btn("Add rule", "cfg-rule", true)),
);
section("Preferences and safety");
setting(
  "brings",
  "What Atlas brings",
  <>
    {label("Cadence")}
    {tabs(["Balanced"], ["Quiet"], ["Eager"])}
    {label("Hours and daily cap", "cfg-hours")}
    {list(
      row("clock", "8:00 am to 6:00 pm", "New York", "cfg-hours"),
      row("bell", "10 notifications a day", "cfg-hours"),
    )}
    {label("Cards")}
    {list(toggle("Dollar estimates on cards"), toggle("Automated problem alerts", false))}
    {label("Watching", "cfg-hooks", "Delivery")}
    {list(
      row("eye", "Renewals closing this month", null, "cfg-watch"),
      row("plus", "Add something to watch", null, "cfg-watch"),
    )}
    {label("Learned", "cfg-learned")}
    {row("book", "See what Atlas knows", null, "memory")}
  </>,
);
setting(
  "safety",
  "Safety & spend",
  <>
    {label("Emergency stop")}
    <div className="card">
      <div className="spread">
        <h3>Atlas is running</h3>
        {pill("Running", "play")}
      </div>
      <p>Stop Atlas across your devices.</p>
      <div className="rule">
        {field("Reason", "")}
        {actions(btn("Stop Atlas", "cfg-stop", true, "stop"))}
      </div>
    </div>
    {label("Rolling spend caps")}
    {field("Hourly cap · USD", "25")}
    {field("Daily cap · USD", "100")}
    <small>These limits apply to the last hour and the last 24 hours.</small>
  </>,
  actions(btn("Save limits", "cfg-limits", true)),
);
setting(
  "privacy",
  "Privacy",
  <>
    {intro("Your data", "Review what Atlas remembers and the actions it took for you.")}
    {settings(["book", "What Atlas knows", "memory"], ["layers", "Activity", "activity"])}
    {label("Export or delete")}
    {list(
      row("download", "Export everything", null, "cfg-export"),
      row("trash", "Forget everything", null, "cfg-forget"),
    )}
    {label("Learn more")}
    {list(row("out", "Privacy policy"), row("help", "Delete your data"))}
  </>,
);
section("Security and devices");
setting(
  "vault",
  "Vault",
  <>
    {tabs(["Logins"], ["Details", "cfg-details"], ["Secrets", "cfg-secrets"])}
    {search("Search vault")}
    {label("Logins · 2", "cfg-key-status")}
    {list(
      row("lock", "Bennett portal", "h•••@sales.example", "cfg-login"),
      row("lock", "Travel desk", "h•••@sales.example"),
    )}
    {label("Manage")}
    {list(
      row("plus", "Add a login", null, "cfg-login-new"),
      row("upload", "Import CSV", null, "cfg-csv"),
    )}
    {label("Backup")}
    {list(
      row("download", "Export backup", null, "cfg-backup"),
      row("reload", "Restore backup", null, "cfg-restore"),
    )}
    <div className="note flex">
      <I n="lock" />
      Unlocked on this device
    </div>
  </>,
);
setting(
  "where",
  "Where Atlas runs",
  <>
    {intro("Connected to Atlas Cloud")}
    {list(
      row("globe", "Sales team", "Online"),
      row("computer", "Hannah’s MacBook", "Available for Mac tasks", "cfg-hosts"),
    )}
    {label("Another computer", "cfg-hosts", "Manage")}
    {row("link", "Use a connect code", null, "connect")}
    <div className="note">
      Change files, shortcuts and app access on the computer that runs those tasks.
    </div>
    {label("This phone")}
    {row("phone", "Phone permissions", null, "permissions")}
  </>,
);
setting(
  "permissions",
  "Phone permissions",
  <>
    {intro("On this phone", "You can type a request without turning on the microphone.")}
    {label("Access")}
    {list(
      row("bell", "Notifications", "Allowed"),
      row("mic", "Microphone", "Ask when used", "voice-start"),
      row("camera", "Camera", "Ask when used"),
      row("grid", "Photos", "Selected photos only"),
    )}
    {label("Other devices", "cfg-mac", "Mac access")}
    {row("computer", "Hannah’s MacBook", "Manage local access on the Mac", "cfg-mac")}
  </>,
  actions(btn("Open phone settings", null, true, "out")),
);
section("AI and tools");
setting(
  "cfg-models",
  "Models",
  <>
    {tabs(
      ["Language"],
      ["Audio", "cfg-audio"],
      ["Image", "cfg-image"],
      ["Video", "cfg-video"],
      ["Decision", "cfg-decision"],
      ["Embeddings", "cfg-embeddings"],
    )}
    {label("Language model")}
    {list(row("bolt", "DeepSeek Flash", "Active", null, <I n="check" />))}
    {label("Reasoning effort")}
    {tabs(["High"], ["Low"], ["Medium"], ["Max"])}
    {label("Subscriptions")}
    {list(
      row(provider("chatgpt"), "ChatGPT", "Connect", "cfg-chatgpt"),
      row(provider("claude"), "Claude", "Connect", "cfg-claude"),
    )}
    {label("More")}
    {list(
      row("plug", "API providers and local", null, "cfg-apis"),
      row("layers", "Subagents", null, "cfg-subagents"),
      row("clock", "Background tasks", null, "cfg-background"),
      row("scale", "Usage", null, "cfg-usage"),
    )}
  </>,
);
setting(
  "coding",
  "Coding",
  <>
    {intro("Default harness", "Choose how Atlas works on coding tasks.")}
    {list(
      row("term", "Atlas’s coding agent", "Ready", null, <I n="check" />),
      row("eng", "Pi", "Needs Commands", "cfg-run"),
    )}
    <div className="note">Turn on Commands in Connectors to run local harnesses.</div>
    {row("plug", "Open Connectors", null, "connectors")}
  </>,
  actions(btn("Add harness", "cfg-harness", true, "plus")),
);
setting(
  "skills",
  "Skills",
  <>
    {search("Find a skill")}
    {label("Installed", "cfg-skills")}
    {list(
      toggle("Account research", true, "Look up a company before a call."),
      toggle("Account tiering"),
      toggle("Ad review"),
      toggle("Campaign strategist", false),
      toggle("Meeting prep"),
      toggle("Pipeline review"),
    )}
    {label("Manage")}
    {row("plus", "Add a skill", null, "cfg-import-skill")}
  </>,
);
section("Account services");
setting(
  "billing",
  "Billing",
  <>
    {success("card", "Atlas Cloud", "Sales team · Hannah Kowalski")}
    {label("Your plan", "cfg-billing")}
    {list(
      row("check", "Active", "Managed by Sales team"),
      row("out", "Manage plan", "Plan and invoices", "cfg-billing"),
    )}
    {label("More")}
    {row("link", "Invite someone", null, "cfg-invite")}
    {row("help", "Tell us about a problem", null, "feedback")}
  </>,
);
setting(
  "refer",
  "Invite",
  <>
    {success("link", "Your invite link", "Invites aren’t open on this server.")}
    <div className="note">When invites are available, your link will appear here.</div>
  </>,
  actions(btn("Done", "settings", true)),
);
setting(
  "feedback",
  "Tell us",
  <>
    {intro("What happened?", "Describe what you were trying to do and what you saw.")}
    {field("Your feedback", "The calendar opened on the wrong day.", 6)}
    {list(toggle("Include diagnostic logs", false))}
    <p>
      <small>Leave out passwords and private account details.</small>
    </p>
  </>,
  actions(btn("Cancel", "settings"), btn("Send feedback", "cfg-feedback", true)),
);
section("Welcome");
const takeover = (
  id: string,
  title: string,
  heading: string,
  sub: string,
  content: Content,
  dock: Content,
) =>
  page(
    id,
    title,
    null,
    <>
      <div className="hero" style={{ paddingTop: 38 }}>
        <Lockup />
      </div>
      {intro(heading, sub)}
      {content}
    </>,
    { plain: true, dock: <div className="stack">{dock}</div> },
  );
takeover(
  "signedout",
  "Signed out",
  "Sign in to Atlas",
  "Open your Atlas on this phone.",
  <div className="hero" style={{ paddingTop: 70 }}>
    <Orb size={148} />
  </div>,
  <>
    {btn("Sign in to Atlas Cloud", "cfg-cloud", true)}
    {btn("Connect to another computer", "connect")}
  </>,
);
takeover(
  "welcome",
  "Welcome",
  "Welcome to Atlas, Hannah.",
  "Connect your mail and calendar so Atlas can prepare for your day.",
  <>
    {label("Choose an account")}
    {list(
      row(provider("google"), "Google", "Gmail and Google Calendar", "cfg-google"),
      row(provider("microsoft"), "Microsoft", "Outlook and Calendar", "cfg-microsoft"),
    )}
    <div className="note flex">
      <I n="shield" />
      Nothing goes out unless you ask or your rules allow it.
    </div>
  </>,
  btn("Skip for now", "home"),
);
takeover(
  "setup",
  "Setting up",
  "Setting up your Atlas",
  "Atlas opens by itself when it’s ready.",
  <>
    <div className="hero" style={{ paddingTop: 50 }}>
      <Orb size={106} state="thinking" />
    </div>
    {list(
      row("check", "Signed in", "hannah@sales.example"),
      row("reload", "Connecting Google"),
      row("clock", "Preparing your first brief"),
    )}
  </>,
  btn("Continue", "home"),
);
section("Access");
takeover(
  "plan",
  "Your plan",
  "Start your Atlas",
  "Your own private Atlas, working through your mail, calendar and apps.",
  <>
    {label("What you get")}
    {row("globe", "Use Atlas across devices", "On your phone, computer and the web.")}
    {row("shield", "You decide what goes out", "Review actions or set your own rules.")}
    {row("repeat", "Keep work moving", "Run routines on a schedule.")}
  </>,
  <>
    {btn("Start your plan", "cfg-pending", true)}
    {btn("Check again", "home")}
  </>,
);
takeover(
  "connect",
  "Connect elsewhere",
  "Connect to another computer",
  "On your computer, open Settings and choose Where Atlas runs.",
  <>
    {label("From your computer")}
    {field("Paste the connect code", "")}
    <div className="note flex">
      <I n="lock" />
      Only use a code from a computer you trust.
    </div>
  </>,
  <>
    {btn("Connect", "cfg-switch", true)}
    {btn("Cancel", "signedout")}
  </>,
);
takeover(
  "grants",
  "Permissions",
  "Turn on your microphone",
  "Atlas needs access to hear you on this phone. You can keep typing while it’s off.",
  <>
    {label("Phone access")}
    {list(row("mic", "Microphone", "Off"), row("bell", "Notifications", "Allowed"))}
  </>,
  <>
    {btn("Open phone settings", null, true, "out")}
    {btn("Keep typing", "compose")}
  </>,
);
section("Self-hosted and recovery");
takeover(
  "ai",
  "Which AI",
  "Which AI?",
  "Choose the model your connected Atlas will use.",
  <>
    {label("Subscriptions")}
    {list(
      row(provider("claude"), "Claude", null, "cfg-claude"),
      row(provider("chatgpt"), "ChatGPT", null, "cfg-chatgpt"),
    )}
    {label("API provider")}
    {row("bolt", "DeepSeek Flash", "Ready", null, <I n="check" />)}
    {row("plug", "Other providers", "Manage on your computer", "cfg-models")}
  </>,
  btn("Continue", "welcome", true),
);
setting(
  "websearch",
  "Search",
  <>
    {intro("Web search", "Choose how your self-hosted Atlas searches the web.")}
    {label("Provider")}
    {list(
      row("search", "Automatic", "Use available providers", null, <I n="check" />),
      row("globe", "Add a search provider", null, "cfg-search"),
    )}
    {label("More settings")}
    {row("bolt", "Models", "Language, audio and embeddings", "cfg-models")}
    {row("computer", "Where Atlas runs", null, "where")}
  </>,
);
takeover(
  "offline",
  "Offline",
  "Atlas is offline",
  "Your phone can’t reach Atlas. Check your connection before trying again.",
  <>
    {label("Last connected")}
    {row("clock", "Today at 9:38 am", "Atlas Cloud")}
    <div className="note">Pending approvals will be available when you reconnect.</div>
  </>,
  <>
    {btn("Try again", "home", true)}
    {btn("Connection settings", "where")}
  </>,
);
section("Continuity");
detail(
  "devices",
  "System and security",
  "settings",
  <>
    {label("Security")}
    {settings(
      ["stop", "Safety & spend", "safety"],
      ["lock", "Vault", "vault"],
      ["eye", "Privacy", "privacy"],
    )}
    {label("System")}
    {settings(
      ["computer", "Where Atlas runs", "where"],
      ["mic", "Phone permissions", "permissions"],
      ["pen", "Tell us", "feedback"],
    )}
    {list(
      row("mic", "Voice & keys", "On your Mac", "cfg-keys"),
      row("reload", "Updates", null, "cfg-updates"),
    )}
    {label("Self-hosted")}
    {row("search", "Search", "Web search providers", "websearch")}
    <div className="note">
      Manage Voice & keys, desktop updates and file access on the computer that runs Atlas.
    </div>
  </>,
);
detail(
  "screen",
  "Cloud computer",
  "task",
  <>
    <div className="spread">
      {pill("Paused", "pause")}
      <small>Cloud computer · Connected</small>
    </div>
    {intro("Sign in to continue", "Atlas needs you to sign in to the Bennett portal.")}
    <div className="card">
      <small className="flex">
        <I n="lock" />
        portal.bennett.example
      </small>
      <div className="success">
        {tile("browser")}
        <h3>Bennett supplier portal</h3>
        <small>Waiting for sign-in</small>
      </div>
    </div>
    <div className="note">
      Take over to sign in privately. Hand back when you’re ready for Atlas to continue.
    </div>
  </>,
  actions(btn("Not now", "later"), btn("Take over", "handoff", true)),
);
detail(
  "handoff",
  "Private session",
  "screen",
  <>
    {pill("Private session", "lock")}
    {intro("Bennett supplier portal")}
    <div className="card">
      <small className="flex">
        <I n="lock" />
        portal.bennett.example
      </small>
      {success("check", "Signed in", "Welcome, Hannah. Your order forms are ready.")}
      <div className="rule">{row("file", "October order form", "PDF · 2 pages")}</div>
    </div>
    <p>Atlas is paused until you hand back control.</p>
  </>,
  <>
    <small className="center">Cloud computer · You’re in control</small>
    {actions(btn("Hand back", "chats", true))}
  </>,
);
section("Inbox states");
detail(
  "aside",
  "Set aside",
  "needs",
  <>
    {intro("Set aside")}
    <RecentReminders />
    {label("Later today")}
    {list(row("clock", "Post in #deals", "Today at 2 pm · Slack", "slack"))}
    {label("Tomorrow")}
    {list(row("mail", "Alvarez pilot dates", "Tomorrow at 9 am", "second"))}
    {label("No reminder")}
    {row("doc", "Review the sales deck", "Set aside yesterday", "piece")}
  </>,
);
detail(
  "done",
  "Done",
  "needs",
  <>
    {intro("Done")}
    {label("Today")}
    {list(
      row("check", "Sent email to Claire", "9:41 am · Gmail", "receipt"),
      row("check", "Invited David", "9:12 am · Calendar", "meeting"),
    )}
    {label("Yesterday")}
    {row("check", "Updated the Bennett deal", "5:13 pm · HubSpot", "deal")}
    {row("check", "Shared Field notes", "4:15 pm · Make", "site")}
  </>,
);
page(
  "empty",
  "All caught up",
  "needs",
  <>
    {success("check", "Nothing needs you", "Atlas will bring new decisions here.")}
    {label("Up next", "calendar", "Calendar")}
    {slot("10:30 am", "Bennett renewal", "Brief ready", "meeting")}
    {label("Recent activity")}
    {row("mail", "Sent pricing note to Claire", "9:41 am · Gmail", "receipt")}
    {row("sun", "Wrote your morning brief", "8:00 am · Routine", "brief")}
  </>,
  { right: key("layers", "activity") },
);
