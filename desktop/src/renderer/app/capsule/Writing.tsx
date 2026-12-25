// A writing review shows plain text. Only the user's choice goes back to the owner of the take.
import type { CapsuleAction, CapsuleView } from "../../../preload/bridge";
import { writingExplanation, writingHeading } from "../../../shared/writing-words";
import { Caps, CloseKey } from "./sheet-parts";

type Writing = Extract<CapsuleView, { kind: "writing" }>;
type Choice = Extract<CapsuleAction, { kind: "writing" }>["act"];

function choose(id: string, act: Choice) {
  window.atlas.capsule.act({ kind: "writing", id, act });
}

export function WritingBar({ view }: { view: Writing }) {
  return (
    <>
      <span className="capsule-line" aria-hidden="true">
        <span className="capsule-line-words">{writingHeading(view)}</span>
      </span>
      {view.stage === "undo" && (
        <>
          <button type="button" className="capsule-key" onClick={() => choose(view.id, "undo")}>
            Undo
          </button>
          <CloseKey onClose={() => choose(view.id, "close")} />
        </>
      )}
    </>
  );
}

// Mark the edited span without altering either string or cutting through an emoji.
function compared(text: string, other: string) {
  const words = text.split(/(\s+)/u);
  const against = other.split(/(\s+)/u);
  const limit = Math.min(words.length, against.length);
  let start = 0;
  while (start < limit && words[start] === against[start]) start++;
  let end = 0;
  while (start + end < limit && words.at(-end - 1) === against.at(-end - 1)) end++;
  const stop = words.length - end;
  if (start === stop || (start === 0 && end === 0)) return text;
  return (
    <>
      {words.slice(0, start).join("")}
      <mark>{words.slice(start, stop).join("")}</mark>
      {words.slice(stop).join("")}
    </>
  );
}

export function WritingSheet({ view }: { view: Writing }) {
  const { stage, text, original, replace, id } = view;
  const heard = stage === "review" && original && original !== text ? original : null;
  const detail = writingExplanation(view);
  const copies = stage === "held" || (stage === "uncertain" && text !== "");
  const main = copies ? "Copy" : replace ? "Replace" : "Insert";
  return (
    <>
      <div className="sheet-top">
        <p className="sheet-line" title={writingHeading(view)}>
          {writingHeading(view)}
        </p>
        <CloseKey onClose={() => choose(id, "close")} />
      </div>
      {heard && (
        <div className="sheet-versions sheet-versions-head">
          <span>As spoken</span>
          <span>Edited</span>
        </div>
      )}
      <div className="sheet-body">
        {detail && <p className="sheet-writing-note">{detail}</p>}
        <div className={heard ? "sheet-versions" : undefined}>
          {heard && (
            <div role="group" aria-label="As spoken">
              <p className="sheet-text" dir="auto">
                {compared(heard, text)}
              </p>
            </div>
          )}
          <div role={heard ? "group" : undefined} aria-label={heard ? "Edited" : undefined}>
            <p className="sheet-text" dir="auto">
              {heard ? compared(text, heard) : text}
            </p>
          </div>
        </div>
      </div>
      {(stage === "review" || copies) && (
        <div className="sheet-foot sheet-writing-keys">
          {heard && (
            <button
              type="button"
              className="sheet-act"
              data-quiet=""
              onClick={() => choose(id, "original")}
            >
              {replace ? "Replace as spoken" : "Insert as spoken"}
            </button>
          )}
          <button
            type="button"
            className="sheet-act"
            data-main-key=""
            onClick={() => choose(id, copies ? "copy" : "accept")}
          >
            <span>{main}</span>
            {stage === "review" && <Caps caps={["Tab"]} />}
          </button>
        </div>
      )}
    </>
  );
}
