// A writing review shows plain text. Only the user's choice goes back to the owner of the take.
import type { CapsuleAction, CapsuleView } from "../../../preload/bridge";
import { CloseKey } from "./sheet-parts";

type Writing = Extract<CapsuleView, { kind: "writing" }>;
type Choice = Extract<CapsuleAction, { kind: "writing" }>["act"];

function choose(id: string, act: Choice) {
  window.atlas.capsule.act({ kind: "writing", id, act });
}

function heading({ app, stage, replace, notice }: Writing): string {
  switch (stage) {
    case "review":
      return `${replace ? "Replace selection" : "Insert"} in ${app}?`;
    case "held":
      return app ? `Text for ${app}` : "Your text";
    case "uncertain":
      return `Change unconfirmed in ${app}`;
    case "working":
      return `${notice ?? "Writing…"} · ${app}`;
    case "undo":
      return `${replace ? "Replaced selection" : "Inserted"} in ${app}`;
    case "restored":
      return `Restored in ${app}`;
  }
}

function explanation(view: Writing): string | undefined {
  if (view.stage === "held")
    return view.notice ?? "Nothing was inserted. Copy the words to keep them.";
  if (view.stage === "uncertain") return view.notice ?? "Check the app before trying again.";
  if (view.stage === "review") return view.notice;
  return undefined;
}

export function writingStatus(view: Writing): string {
  const detail = explanation(view);
  const title = heading(view);
  return detail ? `${title}${title.endsWith("?") ? "" : "."} ${detail}` : title;
}

export function WritingBar({ view }: { view: Writing }) {
  return (
    <>
      <span className="capsule-line" aria-hidden="true">
        <span className="capsule-line-words">{heading(view)}</span>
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
  const detail = explanation(view);
  const copies = stage === "held" || (stage === "uncertain" && text !== "");
  const main = copies ? "Copy" : replace ? "Replace" : "Insert";
  return (
    <>
      <div className="sheet-top">
        <p className="sheet-line" title={heading(view)}>
          {heading(view)}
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
            {main}
          </button>
        </div>
      )}
    </>
  );
}
