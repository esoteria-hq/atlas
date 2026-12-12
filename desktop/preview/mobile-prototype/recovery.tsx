import { Orb } from "./orb";
import {
  actions,
  ask,
  btn,
  detail,
  field,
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
section("Other decisions");
detail(
  "decision-options",
  "Options",
  "approvals",
  <>
    {intro("Before you decide")}
    {list(
      row("eye", "See evidence", null, "why"),
      row("chat", "Ask a question", null, "compose"),
      row("clock", "Set aside", null, "later"),
    )}
    {label("Controls")}
    {list(
      row("shield", "Review your rules", null, "rules"),
      row("stop", "Stop this task", null, "cancel-task"),
      row("trash", "Dismiss this request", null, "dismiss"),
    )}
  </>,
);
detail(
  "controlling",
  "Screen in use",
  "lease",
  <>
    <div className="voiceStage">
      <Orb size={98} state="working" />
      <h2>Finding your order form</h2>
      <p>Atlas is using the screen on Hannah’s MacBook.</p>
    </div>
    {list(
      row("computer", "Hannah’s MacBook", "Connected · 00:24", "where"),
      row("folder", "Downloads", "Looking for October files", "documents"),
    )}
    <div className="note">Moving the mouse on your Mac stops control immediately.</div>
  </>,
  actions(btn("Stop control", "cancelled", true, "stop")),
);
detail(
  "question-time",
  "Timing",
  "answer-voice",
  <>
    {tabs(["2 · Timing"], ["1 · Region", "answer-voice"])}
    {intro("When do you need the list?", "I’ll use your answer to schedule the research.")}
    {list(
      row("clock", "This morning", "Before 10:30 am", "running"),
      row("sun", "By tomorrow", "Before 9:00 am", "running"),
    )}
    {label("First answer")}
    {row("check", "Northeast only", "18 accounts", "answer-voice")}
  </>,
  ask("Give another time"),
);
section("Uncertain outcomes");
detail(
  "delivery",
  "Did it go through?",
  "verifying",
  <>
    {pill("Unconfirmed", "alert", true)}
    {intro(
      "Check your Sent folder",
      "Gmail disconnected while sending. Check before trying again to avoid a duplicate.",
    )}
    {row("mail", "Pricing for today’s review", "To Claire Bennett · 9:41 am", "review")}
    {label("What happened?")}
    {list(
      row("check", "It went through", null, "confirmed"),
      row("x", "It didn’t go through", null, "failed"),
    )}
    {label("What you saw · Optional")}
    {field("Note", "", 2)}
  </>,
  actions(btn("Check later", "later")),
);
detail(
  "failed",
  "Send failed",
  "delivery",
  <>
    {pill("Didn’t send", "alert", true)}
    {intro("Reconnect Gmail", "Your draft is safe. Review it again after reconnecting.")}
    {list(
      row("mail", "hannah@sales.example", "Connection expired", "connectors"),
      row("file", "Pricing for today’s review", "Saved draft", "review"),
    )}
    {label("Other options")}
    {row("copy", "Copy message")}
  </>,
  actions(btn("Later", "later"), btn("Reconnect", "connectors", true)),
);
detail(
  "stale",
  "Draft changed",
  "needs",
  <>
    {intro(
      "This draft was edited on your Mac",
      "Your older version hasn’t been sent. Read the updated draft before approving it.",
    )}
    {label("Latest version")}
    {list(row("computer", "Pricing for 40 seats", "Updated at 9:41 am", "revised"))}
    {label("On this phone")}
    {row("phone", "Pricing for today’s review", "Saved at 9:35 am", "review")}
  </>,
  actions(btn("Open latest", "revised", true)),
);
section("Private forms");
detail(
  "form-request",
  "Private details",
  "task",
  <>
    {intro("Sign in to the supplier portal")}
    <div className="card">
      {row("lock", "portal.bennett.example", "Opens a secure form", "private-form")}
      <p className="rule">Enter details directly on the site. They stay out of chat.</p>
    </div>
    {label("For this task")}
    {row("doc", "Find October’s order form", "Waiting for sign-in", "task")}
  </>,
  actions(btn("Stop", "cancel-task"), btn("Later", "later"), btn("Open", "private-form", true)),
);
detail(
  "private-form",
  "Secure form",
  "form-request",
  <>
    {pill("Private", "lock")}
    {intro("Supplier portal", "portal.bennett.example")}
    {field("Email", "hannah@sales.example")}
    <label className="field">
      <small>Password</small>
      <input type="password" readOnly value="sampleonly" />
    </label>
    {toggle("Save to the Vault", true, "Use this login again on this site.")}
    <p>Cancel ends the request. Go back to leave it waiting.</p>
  </>,
  actions(btn("Cancel", "cancelled"), btn("Submit", "handoff", true)),
);
detail(
  "fill-unknown",
  "Form status",
  "task",
  <>
    {pill("Unconfirmed", "alert", true)}
    {intro(
      "The code may have been entered",
      "The portal disconnected. Check whether you’re signed in before requesting another code.",
    )}
    {list(row("lock", "portal.bennett.example", "One-time code · Status unknown"))}
  </>,
  actions(btn("Cancel", "cancelled", true)),
);
section("Vault requests");
detail(
  "secret",
  "Private key",
  "task",
  <>
    {intro("Connect the sales tool", "The task needs an API key to read your prospect list.")}
    {list(
      row("lock", "Choose a saved key", "Sales tools", "cfg-secrets"),
      row("plus", "Add a private key", "Open the Vault", "cfg-key-add"),
    )}
    <div className="note">Keep keys out of chat. Add them in the Vault.</div>
  </>,
  actions(btn("Not now", "later"), btn("Open Vault", "vault", true)),
);
detail(
  "saved-login",
  "Use saved login",
  "form-request",
  <>
    {intro("Sign in to Bennett")}
    {label("Site")}
    {row("lock", "portal.bennett.example", "Supplier portal")}
    {label("From the Vault")}
    {list(row("key", "hannah@sales.example", "Saved on this account", "cfg-login"))}
    {label("Other options")}
    {row("pen", "Enter a different login", null, "private-form")}
  </>,
  actions(btn("Cancel", "cancelled"), btn("Sign in", "handoff", true)),
);
detail(
  "public-form",
  "Order details",
  "task",
  <>
    {intro("Which order form?", "Atlas needs two details to find the right file.")}
    {field("Month", "October")}
    {field("Customer", "Bennett")}
    {row("file", "Attach a reference", "Optional", "attach")}
  </>,
  actions(btn("Cancel", "cancelled"), btn("Submit", "running", true)),
);
section("Stop and resume");
detail(
  "stuck",
  "Task stopped",
  "task",
  <>
    {pill("Needs you", "pause")}
    {intro(
      "The portal changed",
      "I can’t find the order form on the new page. Show me where to look or sign in again.",
    )}
    {list(
      row("browser", "Open the cloud computer", "portal.bennett.example", "screen"),
      row("lock", "Sign in privately", null, "form-request"),
    )}
    {label("Last completed step")}
    {row("check", "Opened October invoices", "9:34 am", "task")}
  </>,
  ask("Tell Atlas where to look"),
);
detail(
  "cancel-task",
  "Stop this task?",
  "task",
  <>
    {intro(
      "Find October’s order form",
      "Atlas will stop looking for the file and close the pending sign-in request.",
    )}
    <div className="card">
      {info(
        ["Started", "9:32 am"],
        ["Status", "Waiting for sign-in"],
        ["Site", "portal.bennett.example"],
      )}
    </div>
    <p>Files you already saved will stay in Documents.</p>
  </>,
  actions(btn("Keep going", "task"), btn("Stop task", "cancelled", true)),
);
detail(
  "cancelled",
  "Stopped",
  "activity",
  <>
    {success("stop", "The task has stopped", "Atlas is no longer using your computer.")}
    {label("Recent steps")}
    {list(
      row("stop", "Stopped by you", "9:41 am"),
      row("lock", "Sign-in request closed", "9:41 am"),
      row("browser", "Opened the supplier portal", "9:34 am"),
    )}
  </>,
  actions(btn("Activity", "activity"), btn("New chat", "compose", true)),
);
