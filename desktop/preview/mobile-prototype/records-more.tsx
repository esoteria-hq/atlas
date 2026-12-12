import "./records-exceptions";
import "./records-meetings";
import "./records-people";
import "./records-documents";
import "./records-memory";
import "./records-routines";
import "./records-connectors";
import { section, detail, row, success, label, intro, actions, btn, pill } from "./parts";
const states = [
  [
    "calendar",
    "Calendar",
    "Reading your calendars",
    "No meetings today",
    "Find a time or invite someone to a new meeting.",
    "New meeting",
    "newmeeting",
    "Google Calendar didn’t respond.",
    "cal",
  ],
  [
    "meeting",
    "Meeting",
    "Preparing your meeting",
    "No brief yet",
    "Ask Atlas about the guests while you wait.",
    "Ask Atlas",
    "compose",
    "The meeting details couldn’t be read.",
    "people",
  ],
  [
    "people",
    "Rolodex",
    "Finding your contacts",
    "Meet your Rolodex",
    "Connect your mail so Atlas can build a page for each person you work with.",
    "Connect mail",
    "connectors",
    "Atlas couldn’t load your contacts.",
    "people",
  ],
  [
    "routines",
    "Routines",
    "Checking your schedule",
    "Create your first routine",
    "Tell Atlas what to check and when you want to hear about it.",
    "Explore templates",
    "rec-templates",
    "Your schedule is unavailable.",
    "repeat",
  ],
  [
    "activity",
    "Activity",
    "Reading recent activity",
    "Nothing here yet",
    "When Atlas finishes work, you’ll see it here.",
    "Open Home",
    "home",
    "Atlas couldn’t load recent activity.",
    "layers",
  ],
  [
    "documents",
    "Documents",
    "Finding your documents",
    "No documents yet",
    "Briefs, reports and files will appear here.",
    "Open chat",
    "compose",
    "Your documents couldn’t be read.",
    "doc",
  ],
  [
    "memory",
    "What Atlas knows",
    "Reading memory",
    "Start with a preference",
    "Tell Atlas how you like to work.",
    "Remember",
    "rec-remember",
    "Atlas couldn’t read memory.",
    "book",
  ],
  [
    "connectors",
    "Connectors",
    "Checking connected apps",
    "Connect your first app",
    "Choose the apps Atlas can use to help with your work.",
    "Browse apps",
    "rec-apps",
    "Atlas couldn’t check your connections.",
    "plug",
  ],
] as const;
for (const [id, title, loading, empty, note, cta, target, error, mark] of states) {
  section(title + " · availability");
  detail(
    "rec-" + id + "-loading",
    title,
    id,
    <>
      {success(mark, loading, "This may take a moment.")}
      <progress aria-label={loading} />
    </>,
  );
  detail(
    "rec-" + id + "-empty",
    title,
    id,
    success(mark, empty, note),
    actions(btn(cta, target, true)),
  );
  detail(
    "rec-" + id + "-error",
    title,
    id,
    <>
      {pill("Unavailable", "alert", true)}
      {intro(error, "Check your connection and try again.")}
      {label("Other options")}
      {row("home", "Return home", null, "home")}
    </>,
    actions(btn("Try again", id, true, "reload")),
  );
}
