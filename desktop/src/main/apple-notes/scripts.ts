// The fixed JXA scripts Atlas runs in Notes; the user's words reach them only as `run(argv)`
// arguments.

/** A note's place and state, shared by every script: folder, account, locked, and shared when the
 * note or any folder it is in is shared, null when Notes won't say. */
const ABOUT = `
function folderInfo(folder, needAccount) {
  var account = "";
  var shared = null;
  var up = folder;
  for (var depth = 0; depth < 12; depth++) {
    var cls;
    try {
      cls = up.class();
    } catch (e) {
      if (shared === null) shared = "unknown";
      break;
    }
    if (cls === "account") {
      if (shared === null) shared = false;
      if (needAccount) {
        try { account = up.name(); } catch (e) {}
      }
      break;
    }
    if (shared === null) {
      try {
        if (up.shared()) {
          shared = true;
          if (!needAccount) break;
        }
      } catch (e) {
        shared = "unknown";
        if (!needAccount) break;
      }
    }
    try {
      up = up.container();
    } catch (e) {
      if (shared === null) shared = "unknown";
      break;
    }
  }
  return { account: account, shared: shared === "unknown" ? null : shared };
}

function folderShared(folder) {
  return folderInfo(folder, false).shared;
}

function about(note, givenFolder, givenFolderName) {
  var folder = givenFolder || note.container();
  var folderName = givenFolderName !== undefined ? givenFolderName : folder.name();
  var info = folderInfo(folder, true);
  var own = null;
  try { own = note.shared(); } catch (e) { own = null; }
  var inFolder = info.shared;
  var shared = own === true || inFolder === true ? true : own === false && inFolder === false ? false : null;
  return {
    id: note.id(),
    title: note.name(),
    folder: folderName,
    account: info.account,
    modified: note.modificationDate().toISOString(),
    shared: shared,
    locked: note.passwordProtected(),
  };
}
`;

/** argv: the words as a JSON list (lowercase), each the list of its spellings (an apostrophe
 * straight or curly, as Notes keeps what was typed), and the most notes to give. Every word must be
 * in the note's name or its words, in any spelling; one Apple Event finds them all, then only the
 * newest are looked at. */
const SEARCH = `${ABOUT}
function run(argv) {
  var words = JSON.parse(argv[0]);
  var limit = Number(argv[1]);
  var Notes = Application("Notes");
  var found;
  if (words.length === 0) {
    found = Notes.notes;
  } else {
    var each = words.map(function (spellings) {
      var any = [];
      spellings.forEach(function (word) {
        any.push({ name: { _contains: word } }, { plaintext: { _contains: word } });
      });
      return { _or: any };
    });
    found = Notes.notes.whose(each.length === 1 ? each[0] : { _and: each });
  }
  var ids = found.id();
  var dates = found.modificationDate();
  var order = ids.map(function (_, i) { return i; });
  order.sort(function (a, b) { return dates[b] - dates[a]; });
  var notes = [];
  var more = false;
  for (var k = 0; k < order.length; k++) {
    var note = Notes.notes.byId(ids[order[k]]);
    var folder = note.container();
    var folderName = folder.name();
    if (folderName === "Recently Deleted") continue;
    if (notes.length === limit) { more = true; break; }
    var shown = about(note, folder, folderName);
    shown.snippet = shown.locked ? "" : snippet(note.plaintext(), words);
    notes.push(shown);
  }
  return JSON.stringify({ notes: notes, more: more });
}

function snippet(text, words) {
  if (words.length === 0) {
    return text.slice(0, 240).replace(/\\s+/g, " ").trim();
  }
  var lower = text.toLowerCase();
  var at = -1;
  for (var w = 0; w < words.length && at < 0; w++) {
    for (var s = 0; s < words[w].length && at < 0; s++) at = lower.indexOf(words[w][s]);
  }
  var start = Math.max(0, at - 80);
  return text.slice(start, start + 240).replace(/\\s+/g, " ").trim();
}
`;

/** argv: the note's id. A note that isn't there, or is locked, says so instead. */
const READ = `${ABOUT}
function run(argv) {
  var Notes = Application("Notes");
  var note = Notes.notes.byId(argv[0]);
  try { note.name(); } catch (e) { return JSON.stringify({ refused: "not_found" }); }
  var shown = about(note);
  if (shown.locked) return JSON.stringify({ refused: "locked", title: shown.title });
  delete shown.locked;
  shown.text = note.plaintext();
  return JSON.stringify({ note: shown });
}
`;

const REF = `
function ref(shown) {
  return { id: shown.id, title: shown.title, folder: shown.folder, account: shown.account,
    shared: shown.shared };
}
`;

/** argv: the title, the body's HTML (made by Atlas from plain words), a folder's name or "" for
 * Notes' default folder. A folder others can (or may) see is refused: the note would reach them. */
const CREATE = `${ABOUT}${REF}
function run(argv) {
  var Notes = Application("Notes");
  var folder;
  if (argv[2]) {
    var named = Notes.folders.whose({ name: argv[2] })();
    if (named.length === 0) return JSON.stringify({ refused: "no_folder" });
    folder = named[0];
  } else {
    folder = Notes.defaultAccount().defaultFolder();
  }
  if (folderShared(folder) !== false) {
    return JSON.stringify({ refused: "shared_folder", folder: folder.name() });
  }
  var note = Notes.Note({ name: argv[0], body: argv[1] });
  folder.notes.push(note);
  return JSON.stringify({ created: ref(about(note)) });
}
`;

/** argv: the note's id, the HTML to add at its end, "private_only" or "any". Adding sets the whole
 * body, so a note holding what Notes may drop or flatten when it is set (attachments, images,
 * tables, lists, which checklists are among) is refused first; then with "private_only" a note
 * others can, or may, see is left alone. */
const APPEND = `${ABOUT}${REF}
function run(argv) {
  var Notes = Application("Notes");
  var note = Notes.notes.byId(argv[0]);
  try { note.name(); } catch (e) { return JSON.stringify({ refused: "not_found" }); }
  var shown = about(note);
  if (shown.locked) return JSON.stringify({ refused: "locked", title: shown.title });
  var body = note.body();
  var attached = 0;
  try { attached = note.attachments.length; } catch (e) { attached = 0; }
  if (attached > 0 || /<table|<object|<img|<input|<ul|<ol|checklist/i.test(body)) {
    return JSON.stringify({ refused: "would_lose", title: shown.title });
  }
  if (argv[2] === "private_only" && shown.shared !== false) {
    return JSON.stringify({ note: ref(shown), appended: false });
  }
  note.body = body + argv[1];
  return JSON.stringify({ note: ref(shown), appended: true });
}
`;

/** No arguments: touches Notes, so macOS asks the user to allow Atlas the first time. */
const PROBE = `
function run() {
  return JSON.stringify({ accounts: Application("Notes").accounts.length });
}
`;

export const NOTES_SCRIPTS = {
  search: SEARCH,
  read: READ,
  create: CREATE,
  append: APPEND,
  probe: PROBE,
} as const;
