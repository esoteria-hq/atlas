import { MANY_PEOPLE } from "../../src/contract/generated";
import {
  actions,
  btn,
  detail,
  field,
  I,
  info,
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
const save = (id: string) => actions(btn("Cancel", id), btn("Save", id, true));
section("Auto-review rules");
detail(
  "cfg-reach",
  "Auto-review",
  "rules",
  <>
    {label("Last 30 days")}
    <div className="card">
      <h3>48 actions checked</h3>
      <p>Atlas stopped 6 actions. You allowed 4 and turned down 1. One is waiting for you.</p>
      {row("inbox", "Review action", null, "needs")}
    </div>
    {label("Control access")}
    {list(
      row("shield", "Always asks you", "6 safeguards", "cfg-asks"),
      row("chat", "Texts", "1 person allowed", "cfg-texts"),
      row("computer", "Mac apps", "2 always allowed", "cfg-apps"),
      row("folder", "File access", "Hannah’s MacBook", "cfg-files"),
      row("eng", "GitHub repositories", "Selected repositories", "cfg-repos"),
    )}
  </>,
);
detail(
  "cfg-asks",
  "Always asks you",
  "cfg-reach",
  <>
    {intro(
      "Atlas checks with you",
      "These actions still need your approval when Auto-review is on.",
    )}
    {list(
      row("card", "Payments and purchases"),
      row("trash", "Deleting for good"),
      row("lock", "Access changes"),
      row("marketing", "Campaigns"),
      row("people", `Sends to more than ${MANY_PEOPLE} people`),
      row("clip", "Attachments and private links"),
    )}
  </>,
);
detail(
  "cfg-rule",
  "Edit rule",
  "rules",
  <>
    {field("Rule", "Email a customer", 3)}
    {label("List")}
    {tabs(["Ask first"], ["Allow"])}
    {label("Exceptions")}
    {row("shield", "Always asks you", null, "cfg-asks")}
    {label("Manage")}
    {row("trash", "Remove rule", null, "rules")}
  </>,
  save("rules"),
);

section("App and file access");
detail(
  "cfg-texts",
  "Texts",
  "cfg-reach",
  <>
    {intro(
      "Texts from your Mac",
      "Atlas asks first unless you allow a person when you review a text.",
    )}
    {list(toggle("Text anyone without asking", false, "Every text goes without a card."))}
    {label("Always allowed")}
    {list(row("people", "Claire Bennett", "Remove permission", "cfg-reach", <I n="minus" />))}
  </>,
);
detail(
  "cfg-apps",
  "Mac apps",
  "cfg-reach",
  <>
    {intro("Always allowed", "Remove an app to have Atlas ask again.")}
    {list(
      row("mail", "Mail", null, "cfg-reach", <I n="minus" />),
      row("cal", "Calendar", null, "cfg-reach", <I n="minus" />),
    )}
    {label("On Hannah’s MacBook")}
    {list(
      row("eye", "Glances", null, "cfg-glances"),
      row("shield", "System permissions", null, "cfg-mac"),
    )}
  </>,
);
detail(
  "cfg-files",
  "File access",
  "cfg-reach",
  <>
    {pill("Manage on Mac", "computer")}
    {intro("Files in chat", "Review reach and folder permissions on Hannah’s MacBook.")}
    {list(toggle("Reach files anywhere on disk", false))}
    {label("Files and folders")}
    {list(
      row("folder", "Desktop", "Allowed"),
      row("folder", "Documents", "Allowed"),
      row("folder", "Downloads", "Off · Check System Settings", "cfg-mac-access"),
    )}
    <div className="note">macOS asks once for each folder.</div>
  </>,
);

section("Glances and repositories");
detail(
  "cfg-glances",
  "Glances",
  "cfg-apps",
  <>
    {list(toggle("Glances on Hannah’s MacBook", true, "Requires Accessibility on your Mac."))}
    {label("Blocked apps and sites")}
    {list(
      row("lock", "Passwords", null, null, <I n="minus" />),
      row("globe", "portal.bennett.example", null, null, <I n="minus" />),
    )}
    {field("Block app or site", "")}
    {actions(btn("Block", "cfg-glances"))}
    {label("Manage")}
    {row("trash", "Clear Glances history", null, "cfg-clear")}
  </>,
);
detail(
  "cfg-clear",
  "Clear Glances",
  "cfg-glances",
  <>
    {success(
      "trash",
      "Clear Glances history?",
      "Atlas will delete all saved Glances and clear any waiting on this Mac. Your chats, memory and Rolodex stay untouched.",
    )}
    {row("computer", "Hannah’s MacBook")}
  </>,
  actions(btn("Keep", "cfg-glances"), btn("Clear Glances", "cfg-glances", true)),
);
detail(
  "cfg-repos",
  "GitHub repositories",
  "cfg-reach",
  <>
    {intro("Repository access", "Choose which existing repositories Atlas may use.")}
    {label("Sales")}
    {list(toggle("sales/site"), toggle("sales/reports", false), toggle("sales/docs"))}
    {label("Missing a repository?")}
    {row("out", "Manage the GitHub App", "Check your installed repositories.", "connectors")}
  </>,
  save("cfg-reach"),
);

section("What Atlas brings you");
detail(
  "cfg-hours",
  "Hours and daily cap",
  "brings",
  <>
    {intro("Notification hours", "Choose when Atlas can reach you.")}
    {field("From", "8:00 am")}
    {field("Until", "6:00 pm")}
    {row("globe", "Time zone", "New York")}
    {field("Notifications a day", "10")}
  </>,
  save("brings"),
);
detail(
  "cfg-watch",
  "Watching",
  "brings",
  <>
    {intro("What to watch for", "Name something Atlas should bring to you.")}
    {field("Watch for", "A customer asking to change a renewal date.", 3)}
    {label("Already watching")}
    {list(row("eye", "Renewals closing this month", null, null, <I n="minus" />))}
  </>,
  actions(btn("Cancel", "brings"), btn("Add", "brings", true)),
);
detail(
  "cfg-learned",
  "Learned",
  "brings",
  <>
    {intro("What Atlas noticed", "Edit this in your own words.")}
    {field("Preference", "Bring me renewal changes before the weekly sales meeting.", 4)}
    {row("trash", "Forget this preference", null, "brings")}
    {label("More")}
    {row("book", "What Atlas knows", null, "memory")}
  </>,
  save("brings"),
);

section("Real-time events");
detail(
  "cfg-hooks",
  "Event delivery",
  "brings",
  <>
    {label("Event filter")}
    {row("bolt", "Decision model", "Using language model", "cfg-decision")}
    {label("Real-time webhooks")}
    {list(
      row("reload", "Automatic", "Use available delivery", null, <I n="check" />),
      row("link", "Webhook relay", "Set a relay address and token", "cfg-relay"),
      row("globe", "Direct HTTPS", "Use a public address", "cfg-direct"),
      row("clock", "Polling only", "Check for events periodically"),
    )}
  </>,
  save("brings"),
);
detail(
  "cfg-relay",
  "Webhook relay",
  "cfg-hooks",
  <>
    {intro("Relay delivery", "Connect your self-hosted Atlas to a webhook relay.")}
    {field("Relay address", "https://relay.sales.example")}
    {field("Relay token", "••••••••••••")}
  </>,
  save("cfg-hooks"),
);
detail(
  "cfg-direct",
  "Direct HTTPS",
  "cfg-hooks",
  <>
    {intro("Receive webhooks directly", "Enter the public HTTPS address for this Atlas.")}
    {field("Public HTTPS address", "https://atlas.sales.example")}
    {label("Other delivery options")}
    {row("link", "Use a relay instead", null, "cfg-relay")}
  </>,
  save("cfg-hooks"),
);

section("Safety and limits");
detail(
  "cfg-stop",
  "Emergency stop",
  "safety",
  <>
    {pill("Stopped", "stop", true)}
    {intro(
      "Atlas is stopped",
      "Model requests, tool calls and scheduled routines are on hold until you resume. Restarting Atlas won’t clear the stop.",
    )}
    {info(["Since", "Today at 9:41 am"], ["Reason", "Reviewing access"])}
    {label("Review")}
    {row("layers", "Activity", null, "activity")}
  </>,
  actions(btn("Resume Atlas", "safety", true, "play")),
);
detail(
  "cfg-limits",
  "Spend caps",
  "safety",
  <>
    {intro("Rolling spend caps", "Leave a limit blank to remove it. Enter amounts in US dollars.")}
    {field("Last 60 minutes", "0")}
    {pill("Enter a positive amount", "alert", true)}
    {field("Last 24 hours", "100")}
    <div className="note">Your previous limits still apply.</div>
  </>,
  save("safety"),
);
detail(
  "cfg-export",
  "Export everything",
  "privacy",
  <>
    {intro(
      "Save a copy",
      "Keep your export somewhere private. It may include personal information.",
    )}
    {list(
      row("download", "Your Atlas data", "Ready to download"),
      row("lock", "Encrypted Vault backup", "Export saved logins separately", "cfg-backup"),
    )}
  </>,
  actions(btn("Cancel", "privacy"), btn("Download", "privacy", true)),
);

section("Privacy and recovery");
detail(
  "cfg-forget",
  "Forget everything",
  "privacy",
  <>
    {pill("Can’t be undone", "alert", true)}
    {intro(
      "Forget everything?",
      "Atlas will delete every chat, what it knows about you and your Rolodex.",
    )}
    <div className="card">
      <h3>What stays</h3>
      <p>Mail, calendar, files, meeting write-ups and connected tools stay untouched.</p>
      <p>Atlas keeps addresses on your Left out list so it won’t write to those people.</p>
    </div>
    {row("download", "Export a copy first", null, "cfg-export")}
  </>,
  actions(btn("Keep", "privacy"), btn("Forget everything", "cfg-forgotten", true)),
);
detail(
  "cfg-forgotten",
  "Privacy",
  "privacy",
  <>
    {success("check", "Atlas has forgotten", "Your chats, memory and Rolodex have been cleared.")}
    {row("shield", "Check privacy settings", null, "privacy")}
  </>,
  actions(btn("Done", "home", true)),
);
detail(
  "cfg-interrupted",
  "Privacy",
  "privacy",
  <>
    {success(
      "alert",
      "Connection lost",
      "Atlas stopped partway through forgetting. Some or all of your data may already be gone. Reconnect and choose Forget everything again to finish.",
    )}
    {row("globe", "Check your connection", null, "offline")}
  </>,
  actions(btn("Close", "privacy"), btn("Review", "cfg-forget", true)),
);
