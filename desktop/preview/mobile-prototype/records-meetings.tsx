import {
  section,
  detail,
  row,
  list,
  avatar,
  pill,
  success,
  tabs,
  label,
  intro,
  actions,
  btn,
  field,
  info,
  search,
  person,
  renewal,
  provider,
  ask,
} from "./parts";
import { Orb } from "./orb";
const david = row(avatar("DP"), "David Park", "Finance · Sales team");
const when = "Wednesday, October 14 · New York time";
const blocks = list(
  row("clock", "9:00 to 9:30 am", "Wednesday, October 14"),
  row("clock", "11:00 to 11:30 am", "Thursday, October 15"),
);
section("Calendar accounts and guests");
detail(
  "rec-account",
  "Calendar",
  "newmeeting",
  <>
    {intro("Send invitations from", "Choose an account for this meeting.")}
    {label("Google Calendar")}
    {list(
      row(
        provider("google"),
        "Sales team",
        "hannah@sales.example",
        "newmeeting",
        pill("Selected", "check"),
      ),
      row(provider("google"), "Personal", "hannah@personal.example", "newmeeting"),
    )}
    {label("Outlook")}
    {row(provider("microsoft"), "Sales", "Sign in again", "connectors")}
  </>,
  actions(btn("Connect another account", "connectors", false, "plus")),
);
detail(
  "rec-guests",
  "Add guests",
  "newmeeting",
  <>
    {field("Name or email", "Claire")}
    {label("In your Rolodex")}
    {list(
      row(
        avatar("CB"),
        "Claire Bennett",
        "claire@bennett.example",
        "rec-availability",
        pill("Add", "plus"),
      ),
    )}
    {label("Invited · 1")}
    {david}
    <p>Paste an email address to invite someone new.</p>
  </>,
  actions(btn("Done", "newmeeting", true)),
);
detail(
  "rec-attendees",
  "Guests",
  "meeting",
  <>
    {intro("Bennett renewal", "Today, 10:30 to 11:00 am")}
    {search("Find a guest")}
    {label("In the call · 2")}
    {list(row(avatar("HK"), "Hannah Kowalski", "You · Organizer"), person)}
    {label("Invited")}
    {david}
    {label("Related")}
    {renewal}
  </>,
  ask("Ask about the guests"),
);
section("Offering time");
detail(
  "rec-availability",
  "Find time",
  "find",
  <>
    {intro("Your open times", when)}
    {tabs(["30 min"], ["15 min"], ["45 min"], ["1 hour"])}
    {label("Availability", "rec-guests", "Edit guests")}
    {list(
      row(avatar("CB"), "Claire Bennett", "Calendar unavailable"),
      row(avatar("DP"), "David Park", "Free at both times"),
    )}
    <div className="note">
      Claire can choose a time from the link. I couldn’t check her calendar.
    </div>
    {label("Select times")}
    {blocks}
  </>,
  actions(btn("Invite", "newmeeting"), btn("Offer times", "rec-offer", true)),
);
detail(
  "rec-offer",
  "Send the link",
  "rec-availability",
  <>
    {field("Meeting name", "Bennett pricing follow-up")}
    {label("Who can pick?")}
    {list(person, david)}
    <p>The first person to choose a time books it for everyone.</p>
    {label("Two options", "rec-availability", "Change")}
    {blocks}
  </>,
  actions(btn("Cancel", "find"), btn("Send the link", "rec-wait", true)),
);
detail(
  "rec-wait",
  "Waiting for a reply",
  "calendar",
  <>
    {pill("Link sent", "link")}
    {intro("Bennett pricing follow-up", "30 min · New York time")}
    {label("Sent to")}
    {list(person, david)}
    {label("Offered times")}
    {blocks}
    <div className="note">When someone chooses a time, the meeting will appear in Calendar.</div>
  </>,
  actions(btn("Back to Calendar", "calendar", true)),
);
section("Meeting capture");
detail(
  "rec-unscheduled",
  "New recording",
  "calendar",
  <>
    {intro(
      "No calendar invite?",
      "Record a conversation on your Mac and keep the notes in Calendar.",
    )}
    {field("Meeting name", "Bennett pricing check")}
    {label("Recording on")}
    {list(row("computer", "Hannah’s MacBook", "Connected"), row("mic", "Microphone", "Ready"))}
    <div className="note">Ask everyone for permission before you start recording.</div>
  </>,
  actions(btn("Cancel", "calendar"), btn("Continue", "rec-consent", true)),
);
detail(
  "rec-consent",
  "Before recording",
  "meeting",
  <>
    {success(
      "mic",
      "Does everyone agree?",
      "Check with everyone on the call before recording audio for a transcript and write-up.",
    )}
    {list(
      row("computer", "Hannah’s MacBook", "Microphone and call audio"),
      row("people", "2 guests", "See who’s here", "rec-attendees"),
    )}
  </>,
  actions(btn("Cancel", "meeting"), btn("Start recording", "record", true)),
);
detail(
  "rec-capture",
  "Recording paused",
  "record",
  <>
    {pill("Needs attention", "alert", true)}
    {intro(
      "Call audio stopped",
      "Check audio sharing on Hannah’s MacBook to capture the rest of the meeting.",
    )}
    {info(
      ["Recorded", "12 min 48 sec"],
      ["Microphone", "Available"],
      ["Call audio", "Unavailable"],
    )}
    {label("Guests")}
    {list(person, david)}
  </>,
  actions(btn("Finish", "rec-processing"), btn("Try again", "record", true)),
);
section("From audio to notes");
detail(
  "rec-processing",
  "Bennett renewal",
  "calendar",
  <>
    <div className="hero">
      <Orb state="listening" size={76} />
      <h2>Writing the transcript</h2>
      <small>24 min of audio · Today at 10:30 am</small>
    </div>
    {list(
      row("check", "Recording uploaded", "Hannah’s MacBook"),
      row("wave", "Transcribing", "In progress"),
      row("doc", "Write-up", "Up next", "writeup"),
    )}
    <div className="note">You can come back to this meeting from Calendar.</div>
  </>,
  actions(btn("Done", "calendar", true)),
);
detail(
  "rec-speaker",
  "Identify speaker",
  "transcript",
  <>
    {intro("Who said this?", "Speaker 3 · 12:18")}
    <div className="card">
      <p>“We can stay on annual billing. It’s already in the budget.”</p>
      {row("play", "Play from 12:18", "Bennett renewal", "transcript")}
    </div>
    {label("People in this meeting")}
    {list(row(avatar("DP"), "David Park", "Finance", null, pill("Selected", "check")), person)}
    {field("Or type a name", "")}
  </>,
  actions(btn("Cancel", "transcript"), btn("Save name", "transcript", true)),
);
detail(
  "rec-audio",
  "Recording details",
  "transcript",
  <>
    {field("Meeting name", "Bennett renewal")}
    {info(["Recorded", "October 13"], ["Duration", "24 min"], ["Device", "Hannah’s MacBook"])}
    {label("Transcript")}
    {list(
      row("people", "Identify speakers", "One unnamed voice", "rec-speaker"),
      row("download", "Download recording", "24 min of audio"),
      row("doc", "Open write-up", null, "writeup"),
    )}
  </>,
  actions(btn("Save name", "transcript", true)),
);
section("Write-up revisions");
detail(
  "rec-rewrite",
  "Rewrite",
  "writeup",
  <>
    {intro("Bennett renewal", "Today at 11:08 am · First version")}
    {label("Current wording")}
    <div className="card">Claire confirmed 40 seats today.</div>
    {field(
      "Tell Atlas what to change",
      "Make clear that 40 is the current count. Claire still needs approval for another ten.",
      4,
    )}
    {row("wave", "Listen to Claire", "11:50 · Transcript", "transcript")}
  </>,
  actions(btn("Cancel", "writeup"), btn("Rewrite", "rec-revision", true)),
);
detail(
  "rec-revision",
  "Updated write-up",
  "writeup",
  <>
    {pill("Updated just now", "check")}
    {intro(
      "The board will review both quotes",
      "Bennett has 40 seats. Claire is seeking approval for 10 more in January.",
    )}
    {label("Decisions")}
    {list(row("check", "Keep annual billing", "David · 12:18", "transcript"))}
    {label("Next steps")}
    {list(row("mail", "Send both quotes", "Hannah · Before 2 pm", "rec-commitment"))}
    {row("thup", "Rate this write-up", null, "rec-feedback")}
  </>,
  actions(btn("Undo rewrite", "writeup", false, "undo"), btn("Done", "meeting", true)),
);
detail(
  "rec-feedback",
  "Write-up feedback",
  "writeup",
  <>
    {intro("How was the write-up?", "Bennett renewal · Tuesday, October 13")}
    {actions(btn("Helpful", null, false, "thup"), btn("Missed detail", null, true, "thdn"))}
    {field("What could be better?", "The board still needs to approve the extra seats.", 4)}
    {row("pen", "Change this write-up", "Tell Atlas what to fix", "rec-rewrite")}
  </>,
  actions(btn("Send feedback", "writeup", true)),
);
section("Meeting follow-through");
detail(
  "rec-commitment",
  "Next step",
  "writeup",
  <>
    {pill("Your promise", "flag")}
    {intro("Send both quotes", "Due before Claire’s board meeting at 2 pm.")}
    {label("From the call")}
    <div className="card">
      “I’ll send both quotes before the board meets.”
      {row("play", "Hannah Kowalski", "12:01", "transcript")}
    </div>
    {label("Related")}
    {list(person, renewal)}
  </>,
  actions(btn("Tell Atlas", "compose"), btn("Ask Atlas to do it", "review", true)),
);
detail(
  "rec-evidence",
  "Check the notes",
  "writeup",
  <>
    {pill("Needs a check", "alert", true)}
    {intro("Ten more seats", "I couldn’t confirm a decision in the recording.")}
    {label("What Claire said")}
    <div className="card">
      “Could we add ten more in January?”{row("wave", "Jump to 11:50", null, "transcript")}
    </div>
    {label("Risk")}
    <p>The board may keep the current seat count. Leave both options in the quote.</p>
  </>,
  actions(btn("Tell Atlas", "rec-rewrite", true)),
);
detail(
  "rec-brief-error",
  "Meeting brief",
  "meeting",
  <>
    {intro("Bennett renewal", "Today, 10:30 to 11:00 am")}
    {tabs(["Brief"], ["Write-up", "writeup"], ["Transcript", "transcript"])}
    <div className="card">
      {pill("Brief unavailable", "alert", true)}
      <p>
        I couldn’t finish preparing this brief. You can still open the deal and read your last
        exchange.
      </p>
    </div>
    {label("Catch up")}
    {list(renewal, row("mail", "Bennett pricing", "Claire · 8:42 am", "history"))}
  </>,
  actions(btn("Try again", "meeting", true, "reload")),
);
