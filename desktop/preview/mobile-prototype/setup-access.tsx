import { Orb } from "./orb";
import {
  actions,
  btn,
  detail,
  field,
  I,
  intro,
  label,
  list,
  pill,
  provider,
  row,
  section,
  success,
  tabs,
  toggle,
} from "./parts";

section("Signing in to Atlas");
detail(
  "cfg-cloud",
  "Atlas Cloud",
  "signedout",
  <>
    <div className="hero">
      <Orb size={96} state="verifying" />
    </div>
    {intro("Finish signing in", "Continue in your browser. Come back here when you’re signed in.")}
    {list(
      row("globe", "Atlas Cloud", "Waiting for sign-in"),
      row("out", "Open browser again", null, "welcome"),
    )}
  </>,
  actions(btn("Cancel", "signedout"), btn("Check again", "welcome", true)),
);
detail(
  "cfg-session",
  "Sign in",
  "offline",
  <>
    {success(
      "lock",
      "Sign in again",
      "Your Atlas Cloud session has ended. Sign in to get back to your chats and tasks.",
    )}
    {list(
      row("mail", "Hannah Kowalski", "hannah@sales.example"),
      row("people", "Use another account", null, "signedout"),
    )}
  </>,
  actions(btn("Sign in", "cfg-cloud", true)),
);
detail(
  "cfg-pending",
  "Your plan",
  "plan",
  <>
    {intro(
      "Waiting for your plan",
      "Finish checkout in the browser, then come back to start Atlas.",
    )}
    {label("Atlas Cloud")}
    {list(
      row("check", "Signed in", "hannah@sales.example"),
      row("card", "Payment pending", "Check your payment method", "cfg-card"),
      row("clock", "Set up your Atlas"),
    )}
  </>,
  actions(btn("Open checkout", "plan"), btn("Check again", "setup", true)),
);

section("Choose a computer");
detail(
  "cfg-hosts",
  "Saved computers",
  "where",
  <>
    {intro(
      "Where Atlas runs",
      "Your conversations, connections and what Atlas knows stay with each Atlas.",
    )}
    {label("Connected")}
    {list(row("globe", "Atlas Cloud", "Sales", null, <I n="check" />))}
    {label("Saved")}
    {list(
      row("computer", "Hannah’s MacBook", "Self-hosted · Online", "cfg-switch"),
      row("computer", "Office PC", "Last seen yesterday", "offline"),
      row("plus", "Connect another computer", null, "connect"),
    )}
    {label("First time")}
    {row("download", "Set up on a computer", "What to do on your Mac or PC", "cfg-install")}
  </>,
);
detail(
  "cfg-switch",
  "Switch Atlas",
  "cfg-hosts",
  <>
    {intro(
      "Use Hannah’s MacBook?",
      "Switching won’t move or delete anything. You can return to Atlas Cloud at any time.",
    )}
    {label("From")}
    {list(row("globe", "Atlas Cloud", "Sales"))}
    {label("To")}
    {list(row("computer", "Hannah’s MacBook", "Self-hosted · Online"))}
    <div className="note">Keep the Mac awake while you use Atlas from your phone.</div>
  </>,
  actions(btn("Cancel", "cfg-hosts"), btn("Switch", "ai", true)),
);
detail(
  "cfg-code",
  "Connect code",
  "connect",
  <>
    {pill("Couldn’t connect", "alert", true)}
    {intro(
      "Get a new code",
      "On the computer you trust, open Settings and choose Where Atlas runs.",
    )}
    {field("New connect code", "")}
    {row("clip", "Paste from clipboard", null, "connect")}
    <div className="note flex">
      <I n="lock" />A connect code gives access to your Atlas. Keep it private.
    </div>
  </>,
  actions(btn("Cancel", "cfg-hosts"), btn("Try again", "cfg-switch", true)),
);

section("Computer setup");
detail(
  "cfg-install",
  "Self-hosted Atlas",
  "cfg-hosts",
  <>
    {intro(
      "Start on your computer",
      "Open Atlas on your Mac or PC. You’ll connect your phone after setup finishes.",
    )}
    {label("On your computer")}
    {list(
      row("check", "Get what Atlas runs on"),
      row("reload", "Get Atlas", "Downloading"),
      row("clock", "Start Atlas"),
    )}
    {label("Help")}
    {list(
      row("computer", "Mac setup paused", null, "cfg-mac-install"),
      row("computer", "PC setup paused", null, "cfg-pc-install"),
    )}
  </>,
  actions(btn("I have a code", "connect", true)),
);
detail(
  "cfg-mac-install",
  "Mac setup",
  "cfg-install",
  <>
    {success(
      "download",
      "Finish installing on your Mac",
      "Atlas needs Apple’s command line tools. Install them on your Mac, then choose Try again in Atlas.",
    )}
    {label("If the download stops")}
    {list(
      row("globe", "Check your connection", "Reconnect the Mac to the internet."),
      row("reload", "Open Atlas again", "Resume setup on the Mac."),
    )}
  </>,
  actions(btn("Back to setup", "cfg-install", true)),
);
detail(
  "cfg-pc-install",
  "PC setup",
  "cfg-install",
  <>
    {intro(
      "Open Atlas normally",
      "If you opened Atlas as an administrator, close it and start it again from the Start menu.",
    )}
    {label("Check your PC")}
    {list(
      row("computer", "Windows", "64-bit Windows 10 or later. ARM PCs need Windows 11."),
      row("term", "Windows PowerShell", "Version 5.1"),
      row("folder", "User folder", "Restart your PC if Windows can’t find it."),
    )}
  </>,
  actions(btn("Back to setup", "cfg-install", true)),
);

section("Mail and calendar setup");
detail(
  "cfg-google",
  "Google",
  "welcome",
  <>
    {row(provider("google"), "Google", "Gmail and Google Calendar")}
    {intro(
      "Connect your account",
      "Choose your account in the browser and review the access Google asks for.",
    )}
    {label("For your first brief")}
    {list(
      row("mail", "Mail", "Surface messages that need a reply."),
      row("cal", "Calendar", "Get ready for your next meeting."),
    )}
  </>,
  actions(btn("Skip", "cfg-grants"), btn("Continue", "cfg-mail", true)),
);
detail(
  "cfg-microsoft",
  "Microsoft",
  "welcome",
  <>
    {row(provider("microsoft"), "Microsoft", "Outlook and Calendar")}
    {intro(
      "Sign-in didn’t finish",
      "Try again in the browser. If your organization manages access, check with your administrator.",
    )}
    {list(
      row("reload", "Retry Microsoft sign-in", null, "cfg-mail"),
      row(provider("google"), "Connect Google instead", null, "cfg-google"),
    )}
  </>,
  actions(btn("Skip for now", "cfg-grants")),
);
detail(
  "cfg-mail",
  "Connected",
  "welcome",
  <>
    {success("check", "Mail and calendar connected", "Atlas can start preparing your first brief.")}
    {list(
      row(provider("google"), "Google", "hannah@sales.example", null, <I n="check" />),
      row(provider("microsoft"), "Connect Microsoft too", null, "cfg-microsoft"),
    )}
  </>,
  actions(btn("Continue", "cfg-grants", true)),
);

section("Phone access");
detail(
  "cfg-grants",
  "Permissions",
  "cfg-mail",
  <>
    {intro(
      "How you use Atlas",
      "Start with what you need. You can change access from phone settings later.",
    )}
    {label("On this phone")}
    {list(
      row("mic", "Microphone", "Talk to Atlas and dictate", "grants"),
      row("bell", "Notifications", "Hear when a decision needs you", "cfg-alerts"),
      row("camera", "Camera and photos", "Choose what you share", "cfg-photos"),
    )}
    {label("Other devices")}
    {row("computer", "Computer permissions", "If you use Atlas on a Mac or PC", "cfg-mac")}
  </>,
  actions(btn("Skip", "home"), btn("Done", "home", true)),
);
detail(
  "cfg-alerts",
  "Notifications",
  "permissions",
  <>
    {success(
      "bell",
      "When Atlas needs you",
      "Get a notification when a task is waiting for your decision.",
    )}
    {list(row("inbox", "Needs you", "You can also find decisions in Atlas.", "needs"))}
    <div className="note">Choose which updates to receive in Account.</div>
  </>,
  actions(btn("Later", "cfg-grants"), btn("Continue", "account", true)),
);
detail(
  "cfg-photos",
  "Camera and photos",
  "permissions",
  <>
    {intro("Share a photo", "You decide which photos Atlas can use with your request.")}
    {label("Photo library")}
    {list(
      row(
        "grid",
        "Selected photos",
        "Change your selection in phone settings.",
        null,
        <I n="check" />,
      ),
    )}
    {label("Camera")}
    {list(
      row("camera", "Access is off", "Allow camera access to take a new photo."),
      row("file", "Choose a file instead", null, "attach"),
    )}
  </>,
  actions(btn("Done", "permissions"), btn("Phone settings", null, true, "out")),
);

section("Computer permissions");
detail(
  "cfg-mac",
  "Hannah’s MacBook",
  "where",
  <>
    {pill("Manage on Mac", "computer")}
    {intro(
      "Let Atlas back in",
      "Turn missing permissions on in System Settings, then reopen Atlas on your Mac.",
    )}
    {list(
      row("mic", "Microphone", "Allowed", "cfg-audio-input"),
      row("hand", "Accessibility", "Off · Write drafts in apps", "cfg-mac-access"),
      row("key", "Input Monitoring", "Allowed · Keyboard shortcuts", "cfg-keys"),
      row("eye", "Screen Recording", "Off · Read what’s on screen", "cfg-mac-access"),
      row("headset", "Meeting audio", "Hear others on recorded calls", "cfg-mac-access"),
      row("browser", "Calls in your browser", "Detect Meet, Zoom and Teams", "cfg-mac-access"),
      row("folder", "Files and folders", "Desktop, Documents and Downloads", "cfg-files"),
      row("lock", "Full Disk Access", "Texts and other apps", "cfg-apps"),
    )}
    {row("computer", "PC permissions", null, "cfg-pc")}
  </>,
);
detail(
  "cfg-mac-access",
  "Restore access",
  "cfg-mac",
  <>
    {intro(
      "On your Mac",
      "Open Privacy & Security in System Settings. Select each permission and turn on Atlas.",
    )}
    {label("Needs attention")}
    {list(
      row("hand", "Accessibility", "Write at the cursor and read the active window."),
      row("eye", "Screen Recording", "See the window you share with Atlas."),
    )}
    <div className="note">
      If Atlas is missing, choose + and select Atlas in Applications. Reopen Atlas to apply your
      changes.
    </div>
  </>,
  actions(btn("Not now", "where"), btn("Done", "cfg-mac", true)),
);
detail(
  "cfg-pc",
  "Office PC",
  "cfg-mac",
  <>
    {pill("Manage on PC", "computer")}
    {intro("PC access", "Open Atlas on your PC to check what’s available there.")}
    {list(
      row("mic", "Microphone", "Talk to Atlas and record your voice."),
      row("headset", "Your calls", "Record both sides of a Meet, Zoom or Teams call."),
      row("folder", "Your files", "Review the folders Atlas can use.", "cfg-files"),
    )}
  </>,
  actions(btn("Saved computers", "cfg-hosts", true)),
);

section("Voice and keys");
detail(
  "cfg-keys",
  "Voice & keys",
  "devices",
  <>
    {pill("Manage on Mac", "computer")}
    {label("Shortcuts")}
    {list(
      row("mic", "Dictate", "Type what you say in any app", "cfg-shortcut"),
      row("chat", "Compose", "Ask Atlas from another app", "cfg-shortcut"),
    )}
    {label("Audio")}
    {list(
      row("headset", "Microphone", "System default", "cfg-audio-input"),
      toggle("Sounds", true, "Play a tone when Atlas starts listening."),
    )}
    {label("App behavior")}
    {list(toggle("Show capsule in recordings", false), toggle("Open Atlas at login"))}
  </>,
);
detail(
  "cfg-shortcut",
  "Shortcuts",
  "cfg-keys",
  <>
    {intro(
      "Change a shortcut",
      "Open Voice & keys on your Mac. Select the key beside Dictate or Compose.",
    )}
    {label("On the keyboard")}
    {list(
      row("key", "Press the new shortcut", "Press Escape to cancel."),
      row("alert", "Shortcut already in use", "Choose another key combination."),
    )}
    {label("If shortcuts stop working")}
    {row("shield", "Input Monitoring", "Check Mac permissions", "cfg-mac")}
  </>,
);
detail(
  "cfg-audio-input",
  "Microphone",
  "cfg-keys",
  <>
    {pill("Hannah’s MacBook", "computer")}
    {label("Dictate and Compose")}
    {list(
      row("mic", "System default", "MacBook Microphone", null, <I n="check" />),
      row("headset", "USB headset", "Available"),
    )}
    {label("Meetings")}
    {list(
      row("mic", "Same as dictation", null, null, <I n="check" />),
      row("more", "Microphone backup order", null, "cfg-order"),
    )}
    <div className="note">Changes on your Mac apply to your next recording.</div>
  </>,
);

section("Audio and updates");
detail(
  "cfg-order",
  "Backup order",
  "cfg-audio-input",
  <>
    {intro(
      "Microphone backup order",
      "Atlas tries these inputs from the top. Change the order on your Mac.",
    )}
    {label("Dictate and Compose")}
    {list(
      row("headset", "1. USB headset", "Disconnected"),
      row("mic", "2. System default", "In use"),
    )}
    {label("Meetings")}
    {list(
      row("mic", "1. MacBook Microphone", "Available"),
      row("headset", "2. USB headset", "Disconnected"),
    )}
  </>,
);
detail(
  "cfg-updates",
  "Updates",
  "devices",
  <>
    {intro("Atlas is up to date", "Manage phone updates in your app store.")}
    {label("Hannah’s MacBook")}
    {list(row("download", "Ready to install", "Restart Atlas on your Mac", "cfg-update-failed"))}
    {label("Mac release channel")}
    {tabs(["Stable"], ["Nightly"])}
    <div className="note">
      Stable receives tested releases. Nightly gets earlier builds. Change channels on your Mac.
    </div>
  </>,
  actions(btn("Open app store", null, true, "out")),
);
detail(
  "cfg-update-failed",
  "Mac update",
  "cfg-updates",
  <>
    {success(
      "alert",
      "Couldn’t check for updates",
      "Make sure your Mac is online. Open Settings in Atlas, choose Updates, then try again.",
    )}
    {list(
      row("reload", "Checking for updates", "Wait for Atlas to finish."),
      row("download", "Ready to install", "Restart Atlas or quit normally to finish."),
    )}
  </>,
  actions(btn("Done", "cfg-updates", true)),
);
