// A Lessons offer card's body (the weekly Lessons review, or the one-time Eager offer): where its yes
// writes and the exact words it adds, takes out or sets. What Atlas noticed leads the card as its
// heading. Its yes (Stop bringing, Allow without asking, Remove it, Set to Eager) is the only thing
// that changes anything; Dismiss keeps things as they are. It takes no edits.
import type { LessonsOffer } from "../../../contract/generated";
import { Lines, QUIET } from "./card-parts";

const WHERE: Readonly<Record<LessonsOffer["changes"], string>> = {
  preferences: "Your Preferences",
  allow_automatically: "Allow automatically",
  standing_checks: "Your Standing checks",
  level: "What Atlas brings you",
};

/** What the press did, said plainly once it went. */
function doneLine(offer: LessonsOffer): string {
  switch (offer.offer) {
    case "stop_bringing":
      return "Added to your Preferences. Atlas stops bringing these.";
    case "send_without_asking":
      return "Added to Allow automatically. It's in Settings → Auto-review.";
    case "still_want":
      return "Taken out. Atlas stops bringing these.";
    case "set_eager":
      return "Set to Eager. It's in Settings → What Atlas brings you.";
    default: {
      const _exhaustive: never = offer.offer;
      return _exhaustive;
    }
  }
}

/** What the card says before its press. */
const beforeLine = (offer: LessonsOffer) =>
  offer.offer === "set_eager"
    ? "Nothing changes until you press it. Your Preference leaves, since the level says it."
    : "Nothing changes until you press it.";

const verbOf = (offer: LessonsOffer) => {
  if (offer.offer === "still_want") return "Takes out of";
  if (offer.offer === "set_eager") return "Sets";
  return "Adds to";
};

export function OfferShown({ offer, done }: { offer: LessonsOffer; done: boolean }) {
  const takesOut = offer.offer === "still_want";
  return (
    <div className="flex flex-col gap-1">
      <Lines lines={[[verbOf(offer), WHERE[offer.changes]]]} />
      <p
        className={takesOut ? "mt-2 whitespace-pre-wrap line-through" : "mt-2 whitespace-pre-wrap"}
      >
        {offer.change}
      </p>
      <p className={QUIET}>{done ? doneLine(offer) : beforeLine(offer)}</p>
    </div>
  );
}
