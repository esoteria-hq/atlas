// Talking to Atlas from Home. Atlas is the sun over the hour; under it float three things to ask,
// and the way to ask anything else. Reach for them and the box opens here, over the things to ask.
import { useStore } from "@nanostores/react";
import { Icon, type IconName } from "../../components/icon";
import { ComposeKeycaps, useSaid } from "../../components/say";
import { useComposeKey } from "../../lib/compose-key";
import { $boxOpen, openBox } from "../../store/atlas-box";
import { useNavigator } from "../../store/nav";
import { startSession, useChatStores, useDayPhrase } from "../session";
import { AskBox } from "./AskBox";

export function HomeAsk({
  nextMeeting,
  starts,
  phrase,
  offline,
}: {
  nextMeeting: string | null;
  starts: boolean;
  /** Whether the day may be asked for by voice here, with no card open to be answered. */
  phrase: boolean;
  /** Atlas can't be reached, which the top bar says: nothing is offered that would go nowhere. */
  offline: boolean;
}) {
  const open = useStore($boxOpen);
  return (
    <div className="home-ask">
      <AskBox />
      {starts && !offline && <HomeStarters nextMeeting={nextMeeting} />}
      {phrase && !offline && <DayPhrase />}
      {!open && !offline && <HowToTalk keys={phrase} />}
    </div>
  );
}

function HomeStarters({ nextMeeting }: { nextMeeting: string | null }) {
  const { chat } = useChatStores();
  const navigator = useNavigator();
  const prompts: readonly (readonly [IconName, string])[] = [
    nextMeeting ? ["cal", `Prep for ${nextMeeting}`] : ["sun", "Brief me on today"],
    ["mail", "Check my unread emails"],
    ["work", "Summarize my open work"],
  ];
  return (
    <div role="group" aria-label="Quick prompts" className="home-starts">
      {prompts.map(([icon, prompt]) => (
        <button
          key={prompt}
          type="button"
          data-raw="chip"
          onClick={() => startSession(chat, navigator, prompt)}
          className="home-start leaf flex h-10 max-w-[280px] min-w-0 items-center gap-2 text-left text-body font-medium text-ink"
        >
          <Icon name={icon} size="s" solid />
          <span className="min-w-0 truncate">{prompt}</span>
        </button>
      ))}
    </div>
  );
}

function DayPhrase() {
  useSaid([useDayPhrase(false)]);
  return null;
}

/** `keys`: the keys to talk are printed here, with no card under it printing them for itself. */
function HowToTalk({ keys }: { keys: boolean }) {
  const compose = useComposeKey();
  const key = keys ? compose : null;
  return (
    <button type="button" data-raw="word" onClick={openBox} className="home-how">
      {key ? (
        <>
          Just type, or {key.how.toLowerCase()} <ComposeKeycaps /> and talk
        </>
      ) : (
        "Just type"
      )}
    </button>
  );
}
