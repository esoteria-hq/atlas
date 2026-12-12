import {
  section,
  detail,
  row,
  list,
  pill,
  tabs,
  label,
  intro,
  actions,
  btn,
  field,
  info,
  search,
  toggle,
  provider,
} from "./parts";
const google = row(provider("google"), "Google", "hannah@sales.example", "rec-manage");
const account = row("people", "Sales team", "hannah@sales.example");
const custom = row("plug", "Sales tools", "sales.example", "rec-custom");
const mac = row("computer", "Hannah’s MacBook", "Connected", "rec-mac");
const token = field("Access token", "••••••••••••");
section("Adding apps");
detail(
  "rec-apps",
  "Add an app",
  "connectors",
  <>
    {search("Search apps")}
    {tabs(["Browse apps"], ["Connected", "connectors"])}
    {label("Online")}
    {list(
      row("globe", "Hosted connections", null, "rec-hosted"),
      row("plug", "Custom MCP", null, "rec-mcp"),
      row("key", "Use your own app", null, "rec-own"),
      row("chat", "Messaging setup", null, "rec-messaging"),
    )}
    {label("On your computer")}
    {list(mac, row("folder", "Local apps", null, "rec-local"))}
  </>,
);
detail(
  "rec-hosted",
  "Hosted connections",
  "rec-apps",
  <>
    {search("Find an app")}
    {label("Sales")}
    {list(row("crm", "HubSpot", "Contacts and deals", "rec-consent-app"), custom)}
    {label("Work")}
    {list(
      row("slack", "Slack", "Reconnect", "slack"),
      row("mail", "Google", "Mail, Calendar and Drive", "rec-consent-app"),
    )}
  </>,
);
detail(
  "rec-consent-app",
  "Connect Google",
  "rec-apps",
  <>
    {intro("Allow access to Google?", "Review what Atlas can use with this account.")}
    {google}
    {label("Requested access")}
    {list(
      row("mail", "Read and send email"),
      row("cal", "Read and create events"),
      row("folder", "Read and save files"),
    )}
    <div className="note">Review tool permissions in Connectors after signing in.</div>
  </>,
  actions(btn("Cancel", "connectors"), btn("Continue", "rec-code", true, "out")),
);
section("Account management");
detail(
  "rec-manage",
  "Google",
  "connectors",
  <>
    {pill("Connected", "check")}
    {intro("Google", "hannah@sales.example")}
    {list(
      row("shield", "Manage tools", null, "tools"),
      row("eye", "Monitoring", "Gmail and Calendar", "rec-monitoring"),
      row("book", "Skills", null, "rec-skills"),
    )}
    {label("Account")}
    {list(
      row("plus", "Add account", null, "rec-consent-app"),
      row("reload", "Sign in again", null, "rec-code"),
      row("minus", "Disconnect", null, "rec-drop"),
    )}
  </>,
);
detail(
  "rec-monitoring",
  "Monitoring",
  "rec-manage",
  <>
    {label("Google")}
    {list(
      row("mail", "Gmail", "Monitoring · Checked just now"),
      row("cal", "Calendar", "Paused"),
      row("folder", "Drive", "On demand"),
    )}
    {label("Other sources")}
    {list(
      row("slack", "Slack", "Interrupted · Sign in again", "slack"),
      row("globe", "Feeds", "Needs setup", "rec-feeds"),
      row("computer", "Mac", "Unavailable"),
    )}
  </>,
);
detail(
  "rec-drop",
  "Disconnect",
  "rec-manage",
  <>
    {intro(
      "Disconnect Google?",
      "Atlas will lose access to this account. Routines that need it may stop working.",
    )}
    {google}
    {label("Uses this account")}
    {list(
      row("sun", "Morning brief", null, "routine"),
      row("cal", "Meeting prep", null, "rec-pre"),
    )}
  </>,
  actions(btn("Cancel", "rec-manage"), btn("Disconnect", "connectors", true)),
);
section("Sign-in methods");
detail(
  "rec-code",
  "Sign in",
  "rec-consent-app",
  <>
    {intro("Finish in your browser", "Enter this one-time code on the sign-in page.")}
    <div className="card">
      <small>Example code</small>
      <h2>ABCD EFGH</h2>
      {row("copy", "Copy code")}
    </div>
    {row("clock", "Waiting for sign-in", "Return here when finished.", "rec-manage")}
  </>,
  actions(btn("Cancel", "connectors"), btn("Open browser", null, true, "out")),
);
detail(
  "rec-own",
  "Use your own app",
  "rec-apps",
  <>
    {tabs(["OAuth"], ["Access token", "rec-token"])}
    {label("App settings")}
    {list(
      row("copy", "Return address", "https://sales.example/return"),
      row("copy", "Scopes", "contacts.read"),
      row("copy", "Optional scopes", "deals.read"),
    )}
    {field("Client ID", "sales-demo")}
    {field("Client secret", "••••••••")}
  </>,
  actions(btn("Save", "rec-consent-app", true)),
);
detail(
  "rec-token",
  "Use your own app",
  "rec-apps",
  <>
    {tabs(["Access token"], ["OAuth", "rec-own"])}
    {intro("Connect with a token", "Use the token from your app’s settings.")}
    {token}
    {account}
  </>,
  actions(btn("Save", "rec-manage", true)),
);
section("Custom connections");
detail(
  "rec-mcp",
  "Custom MCP",
  "rec-apps",
  <>
    {field("Connection name", "Sales tools")}
    {field("Server address", "https://sales.example/mcp")}
    {label("Authentication")}
    {tabs(["Access token"], ["OAuth", "rec-own"], ["None"])}
    {token}
    {row("info", "Review permissions before connecting", null, "rec-mcp-tools")}
  </>,
  actions(btn("Cancel", "connectors"), btn("Check tools", "rec-mcp-tools", true)),
);
detail(
  "rec-mcp-tools",
  "Review tools",
  "rec-mcp",
  <>
    {intro("Sales tools", "sales.example · 3 available tools")}
    {label("Read")}
    {list(
      toggle("Search accounts", true, "Always allow"),
      toggle("List deals", true, "Auto-review"),
    )}
    {label("Change")}
    {toggle("Update deal", false, "Needs approval")}
  </>,
  actions(btn("Connect", "rec-custom", true)),
);
detail(
  "rec-custom",
  "Sales tools",
  "connectors",
  <>
    {pill("Connected", "check")}
    {info(["Server", "sales.example"], ["Sign-in", "Access token"])}
    {label("Manage")}
    {list(
      row("shield", "Permissions", "2 tools enabled", "rec-mcp-tools"),
      row("reload", "Refresh tools", null, "rec-refresh"),
      row("pen", "Edit connection", null, "rec-mcp"),
      row("minus", "Disconnect", null, "rec-drop"),
    )}
  </>,
);
section("Additional app setup");
detail(
  "rec-refresh",
  "Refresh tools",
  "rec-custom",
  <>
    {pill("Refresh failed", "alert", true)}
    {intro("I couldn’t read the tool list", "Check the server address and access token.")}
    {custom}
  </>,
  actions(btn("Edit", "rec-mcp"), btn("Try again", "rec-mcp-tools", true)),
);
detail(
  "rec-messaging",
  "Messaging setup",
  "rec-apps",
  <>
    {intro("Receive messages", "Copy these values into your messaging app’s settings.")}
    {list(
      row("copy", "Callback URL", "https://sales.example/messages"),
      row("lock", "Verification token", "Hidden"),
    )}
    {label("Account")}
    {account}
  </>,
  actions(btn("Done", "connectors", true)),
);
detail(
  "rec-skills",
  "Connector skills",
  "rec-manage",
  <>
    {google}
    {label("Available skills")}
    {list(
      row("mail", "Mail", "Find and draft email", "skills"),
      row("cal", "Calendar", "Schedule meetings", "skills"),
      row("folder", "Drive", "Find and save files", "skills"),
    )}
  </>,
);
section("Access on your Mac");
detail(
  "rec-mac",
  "Mac access",
  "rec-apps",
  <>
    {mac}
    {label("macOS access")}
    {list(row("check", "Calendar", "Allowed"), row("lock", "Files", "Waiting for macOS"))}
    {label("Folders")}
    {list(row("folder", "Sales", "Read access"), row("plus", "Choose a folder on your Mac"))}
    {row("term", "Commands", "Ask every time", "rec-execution")}
  </>,
);
detail(
  "rec-execution",
  "Commands",
  "rec-mac",
  <>
    {intro("Run commands", "Hannah’s MacBook")}
    {list(
      row("check", "Ask every time", "Atlas asks before each command."),
      row(null, "Always allow", "Run without asking."),
      row(null, "Never allow", "Block commands."),
    )}
  </>,
  actions(btn("Save", "rec-mac", true)),
);
detail(
  "rec-local",
  "Local apps",
  "rec-apps",
  <>
    {mac}
    {label("What Atlas reads")}
    {list(
      row("book", "Obsidian", "Choose a vault", "rec-vault"),
      row("globe", "Feeds", "Add a public feed", "rec-feeds"),
      row("browser", "Browsing", "Review access", "rec-browser"),
    )}
  </>,
);
section("Local sources");
detail(
  "rec-vault",
  "Obsidian",
  "rec-local",
  <>
    {label("Vaults found")}
    {list(row("check", "Sales", "Documents / Sales"), row("folder", "Notes", "Documents / Notes"))}
    {label("Other vaults")}
    {row("plus", "Choose a folder on your Mac")}
  </>,
  actions(btn("Save", "rec-local", true)),
);
detail(
  "rec-feeds",
  "Feeds",
  "rec-local",
  <>
    {label("Your feeds")}
    {row("globe", "Account news", "Read 10 minutes ago")}
    {label("Add a feed")}
    {field("Feed name", "Bennett updates")}
    {field("Public HTTPS feed address", "https://bennett.example/feed")}
  </>,
  actions(btn("Add feed", "rec-local", true)),
);
detail(
  "rec-browser",
  "Browsing",
  "rec-local",
  <>
    {mac}
    {label("Status")}
    {toggle("Browsing", true)}
    {label("Access")}
    {row("eye", "What Atlas reads", "Pages opened for your task.")}
  </>,
);
