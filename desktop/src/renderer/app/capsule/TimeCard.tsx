// The time card in the sheet, in the questions' place: three or four times, best first.
import { clockIn, type Zone } from "../../lib/day-clock";
import { weekdayOf } from "../../lib/time";
import { useState } from "react";
import type { TimeOption } from "../../../shared/time-options";
import { CloseKey, Invite } from "./sheet-parts";

const said = (start: number, zone: Zone) => `${weekdayOf(start, zone)} ${clockIn(start, zone)}`;

export function TimeCard({
  lead,
  options,
  zone,
}: {
  lead: string;
  options: readonly TimeOption[];
  zone?: Zone;
}) {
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
                <span>{said(Date.parse(option.start), zone)}</span>
                {option.theirs && <span className="time-card-theirs">{option.theirs}</span>}
                <span className="time-card-reason">{option.reason}</span>
              </span>
            </button>
          ))}
        </div>
      </div>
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
