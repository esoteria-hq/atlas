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
const back = (id: string, text = "Save") => actions(btn("Cancel", id), btn(text, id, true));
const masked = (title: string) => field(title, "••••••••••••");
section("Vault access");
detail(
  "cfg-key-status",
  "Vault key",
  "vault",
  <>
    {pill("Unlocked", "lock")}
    {intro("Hannah’s MacBook", "Your Vault key stays on the computer running Atlas.")}
    {info(["Source", "Mac Keychain"], ["Key ID", "A18F  29BC  43D0"], ["Entries", "All readable"])}
    {label("Recovery")}
    {list(
      row("key", "Back up your key", "Copy the backup command on your Mac.", "cfg-locked"),
      row("download", "Encrypted backup", "Save logins and contacts", "cfg-backup"),
    )}
  </>,
);
detail(
  "cfg-locked",
  "Vault key",
  "vault",
  <>
    {success(
      "lock",
      "Vault needs attention",
      "Atlas can’t read two entries with the current key. Check your original key on Hannah’s MacBook.",
    )}
    {list(
      row("computer", "Key storage", "Mac Keychain", "cfg-key-status"),
      row("reload", "Restore encrypted backup", null, "cfg-restore"),
    )}
  </>,
  actions(btn("Check again", "vault", true)),
);
detail(
  "cfg-vault-search",
  "Search Vault",
  "vault",
  <>
    {field("Search Vault", "Bennett")}
    {label("Logins")}
    {list(row("lock", "Bennett portal", "h•••@sales.example", "cfg-login"))}
    {label("Addresses, phones and people")}
    {row("people", "Claire Bennett", "Work", "cfg-detail-edit")}
  </>,
);

section("Vault logins");
detail(
  "cfg-login",
  "Bennett portal",
  "vault",
  <>
    {label("Sign-in")}
    {list(
      row("globe", "portal.bennett.example"),
      row("people", "Username", "h•••@sales.example", null, <I n="copy" />),
      row("lock", "Password", "••••••••••••", null, <I n="eye" />),
    )}
    {label("Two-factor authentication")}
    {list(row("clock", "•••  •••", "New code in 18 seconds", null, <I n="copy" />))}
    {label("Manage")}
    {row("trash", "Delete login", null, "cfg-login-delete")}
  </>,
  actions(btn("Edit login", "cfg-login-edit", true)),
);
const login = (existing: boolean) => (
  <>
    {field("Sites · One per line", "portal.bennett.example", 2)}
    {field("Username", "hannah@sales.example")}
    {field(existing ? "New password · Leave blank to keep" : "Password", "")}
    {actions(btn("Generate password", "cfg-password", false, "key"))}
    {field("Nickname", "Bennett portal")}
    {field("Authenticator key · Optional", "")}
  </>
);
detail("cfg-login-new", "New login", "vault", login(false), back("vault", "Add login"));
detail("cfg-login-edit", "Edit login", "cfg-login", login(true), back("cfg-login"));

section("Vault details");
detail(
  "cfg-details",
  "Vault",
  "settings",
  <>
    {tabs(["Details"], ["Logins", "vault"], ["Secrets", "cfg-secrets"])}
    {row("search", "Search Vault", null, "cfg-vault-search")}
    {label("Addresses, phones and people")}
    {list(
      row("people", "Claire Bennett", "Work", "cfg-detail-edit"),
      row("home", "Home", "Hannah Kowalski", "cfg-entry"),
    )}
    {label("Manage")}
    {row("plus", "Add an entry", null, "cfg-entry")}
  </>,
);
const entry = (existing: boolean) => (
  <>
    {field("Label", existing ? "Work" : "Home")}
    {field("Nickname", existing ? "Claire" : "")}
    {field("Name", existing ? "Claire Bennett" : "Hannah Kowalski")}
    {field("Addresses · One per line", "", 2)}
    {field("Phones · One per line", "", 2)}
    {field("Emails · One per line", "", 2)}
    {field("When to use", "")}
    {existing && row("trash", "Delete entry", null, "cfg-detail-delete")}
  </>
);
detail(
  "cfg-entry",
  "New Vault entry",
  "cfg-details",
  entry(false),
  back("cfg-details", "Add entry"),
);
detail("cfg-detail-edit", "Edit entry", "cfg-details", entry(true), back("cfg-details"));

section("Manage Vault entries");
detail(
  "cfg-password",
  "Generate password",
  "cfg-login-new",
  <>
    {intro("New password", "Use a different password for each login.")}
    {masked("Generated password")}
    {row("reload", "Generate another")}
    <div className="note">Save the login to keep the new password in your Vault.</div>
  </>,
  back("cfg-login-new", "Use password"),
);
detail(
  "cfg-login-delete",
  "Delete login",
  "cfg-login",
  <>
    {success(
      "trash",
      "Delete Bennett portal?",
      "This removes the saved username, password and authenticator key from your Vault. Make sure you can still sign in.",
    )}
    {row("lock", "Bennett portal", "h•••@sales.example")}
  </>,
  actions(btn("Keep", "cfg-login"), btn("Delete login", "vault", true)),
);
detail(
  "cfg-detail-delete",
  "Delete entry",
  "cfg-detail-edit",
  <>
    {success(
      "trash",
      "Delete Claire’s details?",
      "Atlas will remove the saved addresses and phone numbers for this entry.",
    )}
    {row("people", "Claire Bennett", "Work")}
  </>,
  actions(btn("Keep", "cfg-detail-edit"), btn("Delete entry", "cfg-details", true)),
);

section("Command secrets");
detail(
  "cfg-secrets",
  "Vault",
  "settings",
  <>
    {tabs(["Secrets"], ["Logins", "vault"], ["Details", "cfg-details"])}
    {intro("Secrets for commands", "Scripts on your cloud computer can use these keys by name.")}
    {list(row("key", "STRIPE_API_KEY", "Replace or delete", "cfg-secret-edit"))}
    <div className="note flex">
      <I n="lock" />
      Saved values stay hidden.
    </div>
  </>,
  actions(btn("Add a secret", "cfg-secret-add", true, "plus")),
);
detail(
  "cfg-secret-add",
  "Add a secret",
  "cfg-secrets",
  <>
    {field("Name", "STRIPE_API_KEY")}
    {field("Value", "")}
    <div className="note">This value will be available to commands on your cloud computer.</div>
  </>,
  back("cfg-secrets"),
);
detail(
  "cfg-secret-edit",
  "Replace secret",
  "cfg-secrets",
  <>
    {intro("STRIPE_API_KEY", "Commands will use the replacement value.")}
    {masked("New value")}
    {label("Remove")}
    {row("trash", "Delete secret", null, "cfg-secret-delete")}
  </>,
  back("cfg-secrets", "Replace"),
);

section("Import logins");
detail(
  "cfg-csv",
  "Import from CSV",
  "vault",
  <>
    {intro("Bring your logins", "Choose a CSV file exported from your password manager.")}
    {list(row("upload", "Choose CSV file", "Up to 5 MB", "cfg-import"))}
    <div className="note">
      CSV files can contain readable passwords. Delete your copy securely after import.
    </div>
  </>,
  actions(btn("Cancel", "vault")),
);
detail(
  "cfg-import",
  "Review import",
  "cfg-csv",
  <>
    {row("file", "Logins.csv", "2 logins ready to import")}
    {label("Selected")}
    {list(
      toggle("Bennett portal", true, "h•••@sales.example"),
      toggle("Travel desk", true, "h•••@sales.example"),
    )}
    {label("Skipped")}
    {row("alert", "Row 4", "Missing site")}
  </>,
  actions(btn("Back", "cfg-csv"), btn("Import 2", "vault", true)),
);
detail(
  "cfg-secret-delete",
  "Delete secret",
  "cfg-secret-edit",
  <>
    {success(
      "trash",
      "Delete this secret?",
      "Scripts using this value may stop working. This won’t revoke the original API key.",
    )}
    {row("key", "STRIPE_API_KEY", "Cloud computer")}
  </>,
  actions(btn("Keep", "cfg-secret-edit"), btn("Delete", "cfg-secrets", true)),
);

section("Encrypted backups");
detail(
  "cfg-backup",
  "Export backup",
  "vault",
  <>
    {intro("Encrypted backup", "Protect your saved logins and contacts with a passphrase.")}
    {masked("Backup passphrase · At least 12 characters")}
    {masked("Confirm passphrase")}
    <div className="note">
      Keep the file and passphrase separate. Anyone with both can open your backup.
    </div>
  </>,
  actions(btn("Cancel", "vault"), btn("Download", "vault", true, "download")),
);
detail(
  "cfg-restore",
  "Restore backup",
  "vault",
  <>
    {intro("Encrypted backup", "Atlas skips entries you already have.")}
    {list(row("file", "Choose backup file", "Up to 10 MB", "cfg-restore-result"))}
    {field("Backup passphrase", "")}
  </>,
  actions(btn("Cancel", "vault"), btn("Restore", "cfg-restore-result", true)),
);
detail(
  "cfg-restore-result",
  "Backup restored",
  "vault",
  <>
    {success(
      "check",
      "Your entries are ready",
      "Atlas added two logins. One entry was already in your Vault.",
    )}
    {list(
      row("lock", "Bennett portal", "h•••@sales.example", "cfg-login"),
      row("lock", "Travel desk", "h•••@sales.example"),
    )}
  </>,
  actions(btn("Open Vault", "vault", true)),
);
