import { atom } from "nanostores";
import { useStore } from "@nanostores/react";
import { Button } from "../../src/renderer/components/ui/button";
import { useEffect, useState } from "react";
import { Pair, Source } from "./capsule";
import { Queue } from "./queue";
import { Review, Edit, Receipt } from "./day";
import { Undo } from "./follow-up";
import { Cue, DecisionResult, Deferred, ReturnToCard } from "./decision-controls";
import {
  actions,
  ask,
  avatar,
  btn,
  detail,
  go,
  I,
  key,
  label,
  list,
  page,
  pill,
  row,
  section,
  slot,
  tabs,
} from "./parts";

section("Capsule placement");
for (const placement of ["Above", "Inside", "Below"] as const) {
  detail(
    "placement-" + placement.toLowerCase(),
    placement,
    "capsules",
    <>
      {tabs(
        ["All 6", "needs"],
        ["Stopping 1", "blockers"],
        ["Questions 1", "questions"],
        ["Approvals 4", "approvals"],
      )}
      <Queue placement={placement} start={1} />
      {label("Next in the queue", "needs", "All")}
      {list(
        row("chat", "Which region should I use?", "Q4 territory research", "question"),
        row("cal", "Invite Claire", "Tomorrow at 9:00 am", "invite"),
        row("crm", "Update seat count", "Bennett · 40 seats", "crm-update"),
      )}
    </>,
    ask("Ask about this card"),
  );
}
section("Card controls and reminders");
detail(
  "capsules",
  "Card controls",
  "needs",
  <>
    <Queue start={4} />
    {label("In progress")}
    {list(
      row("wave", "Give a spoken answer", "Q4 territory research", "capsule-listen"),
      row("computer", "Check screen control", "Hannah’s MacBook", "capsule-control"),
      row("mic", "Return to meeting", "Bennett renewal", "capsule-record"),
    )}
    {label("More")}
    {row("lock", "Private form", null, "capsule-private")}
    {row("inbox", "Set aside", "Review a reminder", "deferred")}
  </>,
  null,
  key("layers", "activity"),
);
detail("deferred", "Reminder", "needs", <Deferred />, <ReturnToCard undo />);
detail(
  "decision-result",
  "Decision",
  "needs",
  <DecisionResult />,
  actions(btn("Back to Needs you", "needs", true)),
);
section("Second draft");
detail(
  "pilot-edit",
  "Edit pilot dates",
  "second",
  <Edit pilot />,
  actions(
    btn("Cancel", "second"),
    <Button variant="primary" form="draft" type="submit">
      Review changes
    </Button>,
  ),
);
detail(
  "pilot-undo",
  "Sending",
  "second",
  <Review pilot pending />,
  <Undo back="second" receipt="pilot-receipt" />,
);
detail(
  "pilot-receipt",
  "Sent",
  "activity",
  <Receipt pilot />,
  actions(btn("Activity", "activity"), btn("Done", "needs", true)),
);

section("Answer in the conversation");
const context = (
  <>
    <div className="bubble mine">Which accounts should I focus on next quarter?</div>
    <p className="answer">
      I found 34 accounts in the sales plan. Should I include the Midwest too?
    </p>
    <div className="sources">
      {row("grid", "Q4 sales plan", "18 Northeast · 16 Midwest", "documents")}
    </div>
  </>
);
detail(
  "capsule-listen",
  "Q4 territory research",
  "chat",
  <>
    {context}
    <Pair status="Listening" wave>
      <Source icon="mic" name="Answering Atlas" />
      <h2 className="mailSubject">“Use both regions.”</h2>
      <p>Review your words before I continue.</p>
      {actions(btn("Cancel", "chat"), btn("Done", "capsule-heard", true, "check"))}
    </Pair>
  </>,
  actions(btn("Choose by hand", "question")),
);
detail(
  "capsule-heard",
  "Confirm answer",
  "chat",
  <>
    {context}
    <Pair status="Microphone off">
      <Source icon="wave" name="You said" />
      <h3>Use both regions.</h3>
      <small>Include all 34 accounts in the comparison.</small>
      {actions(btn("Try again", "capsule-listen"), btn("Confirm", "region-all", true))}
    </Pair>
  </>,
  actions(btn("Change region", "question")),
);
detail(
  "capsule-retry",
  "Connection lost",
  "chat",
  <>
    {context}
    <Pair status="Answer saved">
      <Source icon="wave" name="Use both regions" end={pill("Offline", "alert", true)} />
      <h3>Atlas didn’t get your answer</h3>
      <small>The text is still here. Try again once you’re connected.</small>
      {actions(btn("Close", "chat"), btn("Try again", "capsule-heard", true))}
    </Pair>
  </>,
);

section("Research in progress");
const pausedRegion = atom<boolean | null>(null);
const activeRegion = atom<boolean | null>(null);
export function CurrentTask({ both }: { both?: boolean }) {
  const saved = useStore(activeRegion);
  const region = both ?? saved;
  const paused = useStore(pausedRegion);
  return region === null ? null : (
    <Cue
      text={(paused === region ? "Paused · " : "Researching ") + (region ? 34 : 18) + " accounts"}
      target={region ? "region-all" : "region-ne"}
    />
  );
}

function Research({ both }: { both: boolean }) {
  const paused = useStore(pausedRegion) === both;
  const count = both ? 34 : 18;
  return (
    <>
      <div className="bubble mine">{both ? "Use both regions." : "Northeast only."}</div>
      <Pair status={paused ? "Paused" : "Working · 3 of 4"}>
        <Source icon="grid" name="Q4 sales plan" end={pill(count + " accounts")} />
        <h3>{paused ? "Research paused" : "Checking recent replies"}</h3>
        <progress value={3} max={4} aria-label="Task steps" />
        <p>{both ? "Northeast and Midwest" : "Northeast only"} · Gmail and Slack</p>
        {actions(
          btn("Change", "question"),
          <Button variant="primary" onClick={() => pausedRegion.set(paused ? null : both)}>
            <I n={paused ? "play" : "pause"} />
            {paused ? "Resume" : "Pause"}
          </Button>,
        )}
      </Pair>
      {label("Steps", "task", "Details")}
      {list(
        row("check", "Read the sales plan", "34 accounts"),
        row("check", "Select accounts", count + " included"),
        row(paused ? "pause" : "reload", "Find recent conversations"),
        row("clock", "Rank by next step"),
      )}
    </>
  );
}
for (const both of [false, true]) {
  detail(
    both ? "region-all" : "region-ne",
    both ? "Both regions" : "Northeast",
    "chat",
    <Research both={both} />,
    actions(
      <Button
        variant="quiet"
        onClick={() => {
          activeRegion.set(null);
          pausedRegion.set(null);
          go("job-stop");
        }}
      >
        Stop
      </Button>,
      <Button
        variant="primary"
        onClick={() => {
          activeRegion.set(both);
          go(both ? "capsule-compact" : "capsule-ne");
        }}
      >
        <I n="collapse" />
        Minimize
      </Button>,
    ),
  );
}
function SmallTask({ both }: { both: boolean }) {
  return (
    <>
      <CurrentTask both={both} />
      {label("Today", "calendar", "Calendar")}
      {slot("10:30 am", "Bennett renewal", "30 min · Brief ready", "meeting")}
      {label("Needs you", "needs", "All")}
      <Queue folded start={1} />
      {label("Updates", "activity")}
      {list(
        row("doc", "Pipeline review", "6 slides · Updated 9:12 am", "piece"),
        row("people", "Claire replied about pricing", "Bennett · 8:42 am", "person"),
      )}
    </>
  );
}
page("capsule-compact", "Minimized task", "home", <SmallTask both />, { dock: ask() });

section("Working across apps");
page("capsule-ne", "One region", "home", <SmallTask both={false} />, { dock: ask() });
detail(
  "capsule-control",
  "Screen control",
  "capsules",
  <>
    <Pair status="Using your Mac">
      <Source icon="computer" name="Hannah’s MacBook" />
      <h3>Finding the October order form</h3>
      <small>Atlas can see the screen and use the mouse and keyboard during this task.</small>
      {actions(btn("View task", "controlling"))}
    </Pair>
    {label("Recent steps")}
    {list(
      row("folder", "Opened Downloads", "9:41 am"),
      row("browser", "Found the supplier portal", "9:40 am"),
    )}
    <p>Moving the mouse on your Mac also stops control.</p>
  </>,
  actions(btn("Stop control", "cancelled", true, "stop")),
);
detail(
  "capsule-private",
  "Private details",
  "capsules",
  <>
    <div className="bubble mine">Find October’s order form.</div>
    <p className="answer">The supplier portal needs you to sign in.</p>
    <Pair status="Waiting for you">
      <Source icon="lock" name="portal.bennett.example" />
      <h3>Enter your details privately</h3>
      <small>Use the secure form. Keep passwords and codes out of this chat.</small>
      {actions(btn("Later", "form-request"), btn("Open form", "private-form", true, "lock"))}
    </Pair>
  </>,
  actions(btn("Use saved login", "saved-login")),
);

section("Meeting in progress");
detail(
  "capsule-offer",
  "Meeting starting",
  "calendar",
  <>
    {label("Tuesday, October 13", "calendar", "Calendar")}
    {slot("9:30 am", "Team check-in", "Finished · 15 minutes", "calendar")}
    <Pair withOrb status="Starts in 2 minutes">
      <Source icon="cal" name="Google Meet" end={pill("30 min", "clock")} />
      <h3>Bennett renewal</h3>
      {row(avatar("CB"), "Claire Bennett and you", "10:30 to 11:00 am", "meeting")}
      {row("doc", "Open brief", "Seat count and annual pricing", "meeting")}
      <small>Ask everyone before recording audio on your Mac.</small>
      {actions(btn("Not now", "calendar"), btn("Set up notes", "rec-consent", true))}
    </Pair>
    {slot("2:00 pm", "Pipeline review", "6 guests · 45 minutes", "calendar")}
  </>,
);
function MeetingCapture({ paused }: { paused: boolean }) {
  const [held, setHeld] = useState(paused);
  const [seconds, setSeconds] = useState(18 * 60 + 42);
  useEffect(() => {
    const args = new URLSearchParams(location.search);
    if (held || args.has("gallery") || args.has("board")) return;
    const timer = setInterval(() => setSeconds((n) => n + 1), 1000);
    return () => clearInterval(timer);
  }, [held]);
  const time = Math.floor(seconds / 60) + ":" + String(seconds % 60).padStart(2, "0");
  return (
    <>
      <Pair withOrb status={(held ? "Paused · " : "Recording · ") + time} wave={!held}>
        <Source
          icon="computer"
          name="Hannah’s MacBook"
          end={
            held ? (
              pill("Paused", "pause")
            ) : (
              <span>
                <i className="recording" />
                Live
              </span>
            )
          }
        />
        <h3>Bennett renewal</h3>
        <small>
          {held ? "No new audio is being captured." : "Audio is being recorded on your Mac."}
        </small>
        {actions(
          btn("Brief", "meeting"),
          <Button variant="primary" onClick={() => setHeld(!held)}>
            <I n={held ? "play" : "pause"} />
            {held ? "Resume" : "Pause"}
          </Button>,
        )}
      </Pair>
      {label("Latest transcript", "transcript", "Full text")}
      {row(
        avatar("CB"),
        "Claire Bennett",
        "We can confirm forty seats today. The board needs both options by Friday.",
      )}
      {row(avatar("HK"), "Hannah Kowalski", "I’ll send annual and monthly pricing.")}
    </>
  );
}
for (const paused of [false, true]) {
  detail(
    paused ? "capsule-paused" : "capsule-record",
    paused ? "Paused meeting" : "Taking notes",
    "meeting",
    <MeetingCapture paused={paused} />,
    actions(btn("Stop recording", "rec-processing", true, "stop")),
  );
}
