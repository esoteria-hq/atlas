// The time card in the sheet (FIX-SPEC-PILL P48), in the questions' place: a showing-lane card the
// chat draws too, compact here. A lead line, then three or four times, best first: a dot (filled
// when everyone is free, hollow when someone has a conflict; never the only channel, the reason
// says it in words), the time in the user's zone, the other side's when it differs. Choosing one
// (a click, or the key held and the time said) shows Offer by email, quiet, and Book last as the
// main key. Both answer the question, so the engine's own rule decides what acts: whether Book is
// itself the yes or brings the calendar card (ESO-106). The capsule adds no path of its own.
import { useState } from "react";
import type { TimeOption } from "../../../shared/time-options";
import { CloseKey, Invite } from "./sheet-parts";

const format = new Intl.DateTimeFormat("en-US", {
  weekday: "short",
  hour: "numeric",
  minute: "2-digit",
});

export function TimeCard({ lead, options }: { lead: string; options: readonly TimeOption[] }) {
  const [chosen, setChosen] = useState<TimeOption | null>(null);
  const answer = (words: string) => window.atlas.capsule.act({ kind: "answers", answers: [words] });
  return (
    <>
      <div className="sheet-body time-card">
        {lead && <p className="sheet-lead">{lead}</p>}
        <div className="time-card-rows" role="radiogroup" aria-label={lead || "Times"}>
          {options.map((option) => (
            <button
              key={option.label}
              type="button"
              role="radio"
              aria-checked={chosen?.label === option.label}
              aria-label={`${option.label}. ${option.reason}`}
              className="time-card-row"
              data-free={option.free || undefined}
              onClick={() => setChosen(option)}
            >
              <span className="time-card-dot" aria-hidden="true" />
              <span className="time-card-when">
                <span>{format.format(Date.parse(option.start))}</span>
                {option.theirs && <span className="time-card-theirs">{option.theirs}</span>}
                <span className="time-card-reason">{option.reason}</span>
              </span>
            </button>
          ))}
        </div>
      </div>
      {/* One row (REVIEW-FINAL section 6): before a time is chosen, the invitation and the close
          key; once one is, the close key, Offer by email and Book last. */}
      {chosen ? (
        <div className="sheet-foot sheet-foot-card">
          <span className="sheet-keys">
            <CloseKey />
            <button
              type="button"
              className="sheet-key-words"
              onClick={() => answer(`Offer ${chosen.label} by email`)}
            >
              Offer by email
            </button>
            <button
              type="button"
              className="sheet-act"
              data-main-key=""
              onClick={() => answer(`Book ${chosen.label}`)}
            >
              Book
            </button>
          </span>
        </div>
      ) : (
        <div className="sheet-foot time-card-foot">
          <Invite then="and say a time" />
          <CloseKey />
        </div>
      )}
    </>
  );
}
