// The fixed JXA scripts Atlas runs in Mail.app (osascript -l JavaScript), as Notes' are: the user's
// words reach them only as arguments (`run(argv)`), never in their text, so nothing typed can
// become code. Each prints one JSON object. Reading a message's content never marks it read
// (only opening it in Mail's window would); nothing here opens one or sends anything.

/** A message's place as one id: its account, its mailbox and Mail's own id for it. */
const PLACES = `
function idOf(account, mailbox, message) {
  return JSON.stringify([account.name(), mailbox.name(), message.id()]);
}

function found(id) {
  var place = JSON.parse(id);
  var Mail = Application("Mail");
  var account = Mail.accounts.byName(place[0]);
  var mailbox = place[1] === "INBOX" || place[1] === "Inbox"
    ? Mail.inbox.mailboxes().filter(function (box) { return box.account().name() === place[0]; })[0]
    : account.mailboxes.byName(place[1]);
  if (!mailbox) return null;
  var matched = mailbox.messages.whose({ id: place[2] })();
  return matched.length ? { account: account, mailbox: mailbox, message: matched[0] } : null;
}

function summary(account, mailbox, message, snippetChars) {
  var content = "";
  try { content = message.content() || ""; } catch (e) { content = ""; }
  return {
    id: idOf(account, mailbox, message),
    subject: message.subject() || "",
    sender: message.sender() || "",
    received: message.dateReceived().toISOString(),
    mailbox: mailbox.name(),
    account: account.name(),
    read: message.readStatus(),
    snippet: content.replace(/\\s+/g, " ").trim().slice(0, snippetChars),
  };
}
`;

/** No arguments: every account, its addresses and whether it is on. */
const ACCOUNTS = `
function run() {
  var Mail = Application("Mail");
  return JSON.stringify({
    accounts: Mail.accounts().map(function (account) {
      return { name: account.name(), addresses: account.emailAddresses(), enabled: account.enabled() };
    }),
  });
}
`;

/** argv: query (may be empty), mailbox (empty: each account's inbox), "true" for unread only,
 * days, limit. The newest matches across the mailboxes, one more than the limit to tell there
 * are more. */
const SEARCH = `${PLACES}
function run(argv) {
  var query = argv[0], name = argv[1], unread = argv[2] === "true";
  var since = new Date(Date.now() - Number(argv[3]) * 86400000), limit = Number(argv[4]);
  var Mail = Application("Mail");
  var boxes = name
    ? Mail.accounts().flatMap(function (account) { return account.mailboxes.whose({ name: name })(); })
    : Mail.inbox.mailboxes();
  var test = [{ dateReceived: { _greaterThan: since } }];
  if (unread) test.push({ readStatus: false });
  if (query) test.push({ _or: [{ subject: { _contains: query } }, { sender: { _contains: query } }] });
  var hits = [];
  boxes.forEach(function (box) {
    var matched = box.messages.whose({ _and: test });
    var dates = matched.dateReceived();
    matched().forEach(function (message, at) { hits.push({ box: box, message: message, date: dates[at] }); });
  });
  hits.sort(function (a, b) { return b.date - a.date; });
  return JSON.stringify({
    messages: hits.slice(0, limit).map(function (hit) {
      return summary(hit.box.account(), hit.box, hit.message, 200);
    }),
    more: hits.length > limit,
  });
}
`;

/** argv: the message's id from a search, the most characters of its body. */
const READ = `${PLACES}
function run(argv) {
  var at = found(argv[0]);
  if (!at) return JSON.stringify({ refused: "not_found" });
  var limit = Number(argv[1]);
  var body = at.message.content() || "";
  var said = summary(at.account, at.mailbox, at.message, 200);
  said.to = at.message.toRecipients().map(function (r) { return r.address(); });
  said.cc = at.message.ccRecipients().map(function (r) { return r.address(); });
  said.body = body.slice(0, limit);
  said.truncated = body.length > limit;
  return JSON.stringify({ message: said });
}
`;

/** argv: the draft as JSON ({reply_to, to, cc, subject, body, sender}). Saved to Drafts and closed,
 * never sent; then looked for in Drafts by its subject, so a save Mail dropped says so. */
const DRAFT = `${PLACES}
function run(argv) {
  var draft = JSON.parse(argv[0]);
  var Mail = Application("Mail");
  var outgoing;
  var replied = null;
  if (draft.reply_to) {
    var at = found(draft.reply_to);
    if (!at) return JSON.stringify({ refused: "not_found" });
    replied = at.account;
    outgoing = Mail.reply(at.message, { openingWindow: false, replyToAll: false });
    outgoing.content = draft.body + "\\n\\n" + (outgoing.content() || "");
  } else {
    outgoing = Mail.OutgoingMessage({ subject: draft.subject || "", content: draft.body, visible: false });
    Mail.outgoingMessages.push(outgoing);
    draft.to.forEach(function (address) { outgoing.toRecipients.push(Mail.Recipient({ address: address })); });
  }
  draft.cc.forEach(function (address) { outgoing.ccRecipients.push(Mail.CcRecipient({ address: address })); });
  if (draft.sender) outgoing.sender = draft.sender;
  var subject = outgoing.subject() || "";
  // Saved only when Drafts holds one more with its subject: an older draft with the same subject
  // proves nothing.
  var drafts = function () {
    return Mail.draftsMailbox.messages.whose({ subject: subject })().length;
  };
  var before = drafts();
  outgoing.save();
  outgoing.close({ saving: "yes" });
  var saved = drafts() > before;
  var account = "";
  try {
    account = draft.sender || (replied ? replied.name() : Mail.accounts()[0].name());
  } catch (e) { account = ""; }
  return JSON.stringify({ saved: saved, subject: subject, account: account });
}
`;

/** No arguments: touches Mail, so macOS asks the user to let Atlas control it the first time. */
const PROBE = `
function run() {
  return JSON.stringify({ accounts: Application("Mail").accounts.length });
}
`;

export const MAIL_SCRIPTS = {
  accounts: ACCOUNTS,
  search: SEARCH,
  read: READ,
  draft: DRAFT,
  probe: PROBE,
} as const;
