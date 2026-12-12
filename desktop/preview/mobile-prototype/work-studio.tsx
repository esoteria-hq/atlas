import { RATIOS, KINDS } from "../../src/renderer/app/make/kinds";
import { Orb } from "./orb";
import {
  section,
  detail,
  row,
  list,
  tabs,
  btn,
  actions,
  pill,
  ask,
  intro,
  label,
  field,
  success,
  tile,
  renewal,
  info,
  key,
} from "./parts";
const banner = (
  <div className="art alt">
    <span>OCTOBER</span>
    <strong>
      Field notes
      <br />
      Issue 04
    </strong>
    <span>OPERATIONS</span>
  </div>
);
const deck = (
  <div className="art">
    <span>02 / 06</span>
    <strong>
      October
      <br />
      renewals
    </strong>
    <span>SALES</span>
  </div>
);
const files = list(
  row("doc", "Bennett renewal", "Document", "job-document"),
  row("grid", "Cash forecast", "Sheet", "job-sheet"),
  row("layers", "Pipeline review", "Deck", "piece"),
  row("eye", "October announcement", "Picture", "job-picture"),
);
section("Make something");
detail(
  "job-create",
  "Make",
  "make",
  <>
    {intro("Say what to make")}
    {field("Description", "A clean picture announcing the October issue of Field notes.", 4)}
    {label("What to make", "job-kinds", "More kinds")}
    {tabs(["Picture"], ["Deck", "piece"], ["Document", "job-document"], ["Sheet", "job-sheet"])}
    {list(
      row("grid", "Picture shape", "Landscape · 16:9", "job-ratio"),
      row("clip", "Reference pictures", "1 attached", "job-references"),
      row("spark", "Model", "Automatic", "cfg-models"),
    )}
  </>,
  actions(btn("Make picture", "job-making", true, "up")),
);
detail(
  "job-ratio",
  "Picture shape",
  "job-create",
  <>
    {banner}
    {label("Shape")}
    {list(
      ...RATIOS.map((r) =>
        row(
          <span style={{ width: 30, display: "grid", placeItems: "center" }}>
            <span
              style={{
                width: { "1:1": 22, "4:3": 24, "3:4": 18, "16:9": 28, "9:16": 14 }[r],
                aspectRatio: r.replace(":", "/"),
                border: "1px solid",
                borderRadius: 3,
              }}
            />
          </span>,
          {
            "1:1": "Square",
            "4:3": "Standard",
            "3:4": "Portrait",
            "16:9": "Landscape",
            "9:16": "Tall",
          }[r],
          r,
          "job-create",
          r === "16:9" ? pill("Selected", "check") : null,
        ),
      ),
    )}
  </>,
  actions(btn("Use shape", "job-create", true)),
);
detail(
  "job-references",
  "Reference pictures",
  "job-create",
  <>
    {banner}
    {label("Attached")}
    {list(row("eye", "Field notes.png", "1.2 MB", "job-picture"))}
    {label("Add another")}
    {list(
      row("camera", "Take a photo", null, "permissions"),
      row("plus", "Photo library", null, "job-attachments"),
      row("folder", "Choose file", null, "job-files"),
    )}
  </>,
  actions(btn("Remove", "job-create"), btn("Done", "job-create", true)),
);
section("Make gallery");
detail(
  "job-kinds",
  "More kinds",
  "make",
  <>
    {intro("What to make")}
    {files}
    {label("More")}
    {list(
      row("dashboard", "Canvas", "A tool for your team", "job-canvas"),
      row("browser", "Tool", "Private preview", "site"),
      ...KINDS.filter((kind) => kind.coming).map((kind) => row(kind.mark, kind.word, "Coming")),
    )}
  </>,
  ask("Say what to make"),
);
detail(
  "job-gallery",
  "What Atlas made",
  "make",
  <>
    {tabs(["Marketing"], ["All areas", "make"], ["Sales", "piece"], ["Finance", "job-sheet"])}
    {label("Today", "job-kinds", "Filter")}
    {banner}
    {row("eye", "October announcement", "Picture · 2 versions", "job-picture")}
    {label("Earlier")}
    {list(
      row("globe", "Field notes", "Site · Yesterday", "site"),
      row("play", "Pilot walkthrough", "Video · Monday", "job-video"),
    )}
  </>,
  ask("Say what to make", "job-create"),
);
detail(
  "job-nomade",
  "Make",
  "work",
  <>
    {intro("Make")}
    {success("pen", "Your first piece", "Say what to make and it appears here.")}
    {list(
      row("doc", "Write a 1-page brief", null, "job-create"),
      row("layers", "Make a 6-slide deck", null, "job-create"),
      row("grid", "Make a cash forecast sheet", null, "job-create"),
      row("eye", "Make a picture", null, "job-create"),
    )}
  </>,
  ask("Say what to make", "job-create"),
);
section("Making a picture");
for (const [id, title, note] of [
  ["making", "Making it", "Atlas is making a picture."],
  ["changing", "Changing it", "Version 1 will stay in your gallery."],
  ["failed", "Atlas couldn’t make this", "The reference picture couldn’t be opened."],
] as const) {
  const fail = id === "failed";
  detail(
    "job-" + id,
    "October announcement",
    "job-create",
    <>
      <div className="hero">
        {fail ? tile("alert") : <Orb size={74} state="working" />}
        <h2>{title}</h2>
        <p>{note}</p>
      </div>
      {label("Asked for")}
      {list(
        row(
          "pen",
          id === "changing" ? "Move the headline up" : "Announce the October issue",
          "Picture · 16:9",
          "job-create",
        ),
        row("clip", "Field notes.png", "Reference picture", "job-references"),
      )}
    </>,
    actions(
      btn("Open chat", "chat"),
      fail
        ? btn("Try again", "job-making", true)
        : btn(id === "changing" ? "Show last" : "View picture", "job-picture", true),
    ),
  );
}
section("Picture details");
detail(
  "job-picture",
  "October announcement",
  "job-gallery",
  <>
    {banner}
    {row("eye", "Picture · 16:9", "Version 2 · Just now", "job-details")}
    {actions(btn("Download", "job-download"), btn("Share", "job-share", true))}
    {label("Versions")}
    {list(
      row("check", "Version 2", "Moved headline up", "job-details"),
      row("clock", "Version 1", "First draft", "job-changing"),
    )}
  </>,
  ask("Say what to change", "job-changing"),
  key("more", "job-details"),
);
detail(
  "job-details",
  "Details",
  "job-picture",
  <>
    {banner}
    {label("Asked for")}
    <p>A clean picture announcing the October issue of Field notes.</p>
    {info(["Ratio", "16:9"], ["Made", "Today at 9:32 am"], ["Saved in", "Make · Marketing"])}
    {label("Made from")}
    {row("clip", "Field notes.png", "Reference picture", "job-references")}
  </>,
  actions(btn("Delete", "job-delete"), btn("Save to Drive", "job-drive", true)),
);
detail(
  "job-delete",
  "Delete picture",
  "job-details",
  <>
    {banner}
    {intro(
      "Delete for good?",
      "October announcement will be removed from Make. You can’t undo this.",
    )}
  </>,
  actions(btn("Keep", "job-picture"), btn("Delete for good", "job-gallery", true)),
);
section("Deck versions");
detail(
  "job-slide",
  "Pipeline review",
  "piece",
  <>
    {deck}
    <div className="spread">
      {key("chevl", "piece", "Previous slide")}
      <small>2 of 6</small>
      {key("chev", "job-totals", "Next slide")}
    </div>
    {label("Speaker notes")}
    <p>Start with Bennett. Confirm the seat count before sending the revised quote.</p>
    {renewal}
  </>,
  ask("Say what to change", "job-revise"),
);
detail(
  "job-totals",
  "Pipeline review",
  "job-slide",
  <>
    <div className="art">
      <span>03 / 06</span>
      <strong>40 seats</strong>
      <span>BENNETT</span>
    </div>
    <div className="spread">
      {key("chevl", "job-slide", "Previous slide")}
      <small>3 of 6</small>
      {key("grid", "job-versions", "Versions")}
    </div>
    {label("Sources")}
    {list(renewal, row("file", "Renewal quote", "PDF · 2 pages", "job-pdf"))}
  </>,
  ask("Say what to change", "job-revise"),
);
detail(
  "job-versions",
  "Versions",
  "piece",
  <>
    {deck}
    {label("Pipeline review")}
    {list(
      row("check", "Version 3", "Added Bennett pricing · 9:12 am", "piece"),
      row("clock", "Version 2", "Revised pipeline totals · 8:45 am", "job-revise"),
      row("clock", "Version 1", "First draft · Yesterday", "job-slide"),
    )}
  </>,
  actions(btn("Change version 2", "job-revise", true)),
);
section("Export a file");
detail(
  "job-revise",
  "Change version 2",
  "job-versions",
  <>
    {deck}
    {label("Pipeline review")}
    {field(
      "What to change",
      "Lead with the October renewals. Keep the last slide for next steps.",
      4,
    )}
    <small>Atlas will save a new version.</small>
  </>,
  actions(btn("Cancel", "job-versions"), btn("Change", "piece", true)),
);
detail(
  "job-download",
  "Download",
  "piece",
  <>
    {deck}
    {intro("Pipeline review", "Version 3 · 6 slides")}
    {list(
      row("layers", "Pipeline review.pptx", "2.4 MB", "job-files"),
      row("folder", "Save to Files", "On this phone", "job-files"),
    )}
  </>,
  actions(btn("Download", "job-files", true, "download")),
);
detail(
  "job-drive",
  "Save to Drive",
  "job-details",
  <>
    {banner}
    {field("Name", "October announcement.png")}
    {label("Destination")}
    {list(
      row("folder", "Marketing", "My Drive", "documents"),
      row("mail", "Google Drive", "hannah@sales.example", "connectors"),
    )}
  </>,
  actions(btn("Cancel", "job-details"), btn("Save", "documents", true)),
);
section("Share links");
detail(
  "job-share",
  "Share",
  "piece",
  <>
    {row("people", "Share with people", "By email", "job-named")}
    {label("Pipeline review · Version 3")}
    <p>Anyone with this link can open the shared file until the link expires.</p>
    {label("Expires after")}
    {tabs(["7 days"], ["1 day", "job-link"], ["30 days", "job-link"])}
  </>,
  actions(btn("Create link", "job-link", true, "link")),
);
detail(
  "job-link",
  "Shared link",
  "job-share",
  <>
    {tile("link")}
    {intro("Pipeline review", "Anyone with the link · Expires in 7 days")}
    {list(
      row("layers", "Pipeline review.pptx", "Version 3 · 2.4 MB", "piece"),
      row("clock", "Expires in 7 days", "Change duration", "job-share"),
    )}
    {label("Manage")}
    {row("x", "Revoke link", "Stop future access", "job-revoke")}
  </>,
  actions(btn("Copy link", "piece", true, "copy")),
);
detail(
  "job-revoke",
  "Revoke link",
  "job-link",
  <>
    {tile("lock")}
    {intro(
      "Revoke this link?",
      "People who already downloaded Pipeline review will keep their copies.",
    )}
    {row("layers", "Pipeline review.pptx", "Version 3 · 2.4 MB", "piece")}
  </>,
  actions(btn("Keep link", "job-link"), btn("Revoke", "job-share", true)),
);
section("Site changes");
detail(
  "job-sitehistory",
  "Field notes",
  "site",
  <>
    {banner}
    {label("Changes")}
    {list(
      row("eye", "October issue", "Ready for your yes", "job-publish"),
      row("check", "Shorter introduction", "Accepted · Yesterday", "site"),
      row("pause", "New headline", "Set aside · Monday", "job-aside"),
    )}
  </>,
  ask("Say what to change", "job-siteworking"),
);
detail(
  "job-publish",
  "Review changes",
  "site",
  <>
    {pill("Ready for your yes", "eye")}
    {intro("Field notes", "Issue 04 · Private preview")}
    {banner}
    {label("What changed")}
    <p>Added the October issue and a link to the pilot guide.</p>
    {row("globe", "Preview changes", "Only you can see this version", "site")}
  </>,
  actions(btn("Set aside", "job-aside"), btn("Accept", "job-accepted", true)),
);
detail(
  "job-aside",
  "Set aside",
  "job-sitehistory",
  <>
    {banner}
    {intro("New headline", "The current site is unchanged.")}
    {label("Suggested headline")}
    <div className="note">What buyers ask before they sign</div>
  </>,
  actions(btn("Keep aside", "job-sitehistory"), btn("Review", "job-publish", true)),
);
section("Site progress");
detail(
  "job-siteworking",
  "Changing site",
  "site",
  <>
    <div className="hero">
      <Orb size={72} state="working" />
      <h2>Updating Field notes</h2>
      <p>Adding the October issue.</p>
    </div>
    {label("Current version")}
    {banner}
  </>,
  actions(btn("Stop", "job-sitestopped"), btn("Open chat", "chat", true)),
);
detail(
  "job-sitestopped",
  "Site changes",
  "site",
  <>
    {pill("Stopped", "stop")}
    {intro("Field notes", "Your last accepted version is unchanged.")}
    {banner}
    {label("Last request")}
    {row("pen", "Add the October issue", "Review request", "chat")}
  </>,
  actions(btn("Try again", "job-siteworking", true)),
);
detail(
  "job-accepted",
  "Site changes",
  "job-sitehistory",
  <>
    {banner}
    {success("check", "Changes accepted", "The October issue is now part of Field notes.")}
  </>,
  actions(btn("Open site", "site", true)),
);
