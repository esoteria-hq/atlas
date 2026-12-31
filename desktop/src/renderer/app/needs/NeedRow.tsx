// One thing in line and not open: a tile on Needs you's tray, a row on Home and Work.
import { useEffect } from "react";
import { seenOf } from "../../api/card-seen";
import { kindWords, type Need, needWords, needWorth } from "../../api/needs";
import { figure } from "../../api/worth";
import { AppRowLogo, CardRowMark } from "../approvals/app-logo";
import { FaceStack } from "../approvals/card-people";
import { aboutWords } from "../../components/card-frame";
import { addActable } from "../../store/voice";
import { bookWord } from "../../lib/words";
import { ICON } from "../approvals/card-icons";
import { takesVoice, useActableOf } from "../approvals/card-voice";
import { useCardState } from "../approvals/CardActionState";
import { useLostApp } from "../approvals/lost-app";
import { RowQuickActions, rowPreview } from "./RowQuickActions";
import { HomeRow } from "../home/home-parts";
import { dayOfCard, type FromOf, NeedTag, reachedByNeed } from "./NeedTag";
import { NeedTile } from "./NeedTile";
import { useAskedRow } from "./asked-row";
import { useRowCountdown } from "./row-countdown";
import { markOf, needIcon, needLogo } from "./need-marks";

export function NeedRow({
  need,
  onOpen,
  fromOf,
  tile = false,
}: {
  need: Need;
  onOpen: () => void;
  fromOf: FromOf;
  /** On Needs you's own tray, not a row of Home's or Work's. */
  tile?: boolean;
}) {
  if (need.from === "approval" && need.heldBy)
    return (
      <>
        <HearsOf need={need} />
        <HeldNeed need={need} onOpen={onOpen} tile={tile} />
      </>
    );
  return (
    <>
      <HearsOf need={need} />
      <NeedLine need={need} onOpen={onOpen} fromOf={fromOf} tile={tile} />
    </>
  );
}

/** Lets what is said reach a need whose card isn't open, listed here or not. */
export function HearsOf({ need }: { need: Need }) {
  const voiced = need.from === "approval" && !need.group ? need.part.card : null;
  const actable = useActableOf(voiced);
  useEffect(
    () => (voiced && actable && takesVoice(voiced) ? addActable(voiced.id, actable) : undefined),
    [voiced, actable],
  );
  return null;
}

function NeedLine({
  need,
  onOpen,
  fromOf,
  tile,
}: {
  need: Need;
  onOpen: () => void;
  fromOf: FromOf;
  tile: boolean;
}) {
  const card = need.from === "approval" ? need.part.card : null;
  const group = need.from === "approval" && !!need.group;
  const { title, short, line, detail } = needWords(need);
  const asked = useAskedRow(need);
  const { question, suggestion } = asked;
  const answering = asked.held.held ?? asked.held.said;
  const countdown = useRowCountdown(need, asked.held);
  const refused = need.from === "approval" && !need.group ? need.part.problem : null;
  const day = card && !group ? dayOfCard(card) : null;
  const w = needWorth(need);
  const { stops } = need;
  const from = fromWords(need, fromOf);
  const oneLine = need.when === "now" && need.kind === "unblock";
  // Why it didn't go, the answer it was given, or the one Atlas suggests, says more than the rest.
  const first =
    refused ||
    (answering && `Your answer: ${answering.words}`) ||
    (suggestion && `Suggested: ${suggestion.option} · ${suggestion.why}`) ||
    null;
  const shown = question ?? title;
  const seen = question ?? short;
  const label = `${shown}, ${kindWords(need).toLowerCase()}`;
  const icon = needIcon(need);
  const logo = needLogo(need);
  const end = (
    <>
      <FaceStack addresses={reachedByNeed(need)} />
      <NeedTag need={need} fromOf={fromOf} />
    </>
  );
  const description = [
    stops ? "Atlas is stopped on this" : null,
    first,
    detail,
    tile ? (oneLine ? line || null : null) : line || from || null,
    w ? `${figure(w)} ${bookWord(w.book)}` : null,
    card && !group && card.summary !== shown ? card.summary : null,
  ]
    .filter(Boolean)
    .join(", ");
  if (!tile) {
    // Its leaf has two lines, and what is asked is what they are for: what led to it comes after.
    const [, before, asks] = /^(.+?[.!]) ([^.!]+\?)$/.exec(seen) ?? [];
    return (
      <HomeRow
        icon={icon}
        {...(logo ? { lead: <AppRowLogo id={logo} />, className: "-mx-3" } : {})}
        title={asks ?? seen}
        line={first ?? before ?? detail ?? undefined}
        end={countdown ?? end}
        label={label}
        description={description}
        onOpen={onOpen}
        data={{ "data-need-row": need.key }}
        listKey={need.key}
        seen={seenOf(need)}
      />
    );
  }
  if (countdown) return <div className="need-waits">{countdown}</div>;
  const about =
    first ||
    detail ||
    (day && `${day.over} ${day.day}`) ||
    line ||
    (seen.includes(from) ? "" : from) ||
    rowPreview(need);
  return (
    <NeedTile
      id={need.key}
      icon={icon}
      mark={markOf(need, stops)}
      waits={stops}
      title={seen}
      line={about && !seen.includes(about) ? about : undefined}
      keepsLine={!!first || !!detail || !!day}
      end={end}
      label={label}
      description={description}
      seen={seenOf(need)}
      keys={answering ? undefined : <RowQuickActions need={need} asked={asked} />}
      onOpen={onOpen}
    />
  );
}

/** A card whose app is lost, drawn after the thing that holds it. */
function HeldNeed({
  need,
  onOpen,
  tile,
}: {
  need: Extract<Need, { from: "approval" }>;
  onOpen: () => void;
  tile: boolean;
}) {
  const card = need.part.card;
  const { title, detail } = needWords(need);
  const lost = useLostApp(card);
  const state = useCardState(card);
  const said = [
    title,
    state?.word.toLowerCase(),
    lost ? `held until ${lost.app.name} is reconnected` : null,
  ]
    .filter(Boolean)
    .join(", ");
  const description = [kindWords(need), detail].filter(Boolean).join(", ");
  const end = <NeedTag need={need} fromOf={() => null} />;
  if (tile)
    return (
      <NeedTile
        id={need.key}
        icon={ICON[card.kind]}
        mark={markOf(need, false)}
        title={title}
        line={detail ?? undefined}
        keepsLine
        end={end}
        heldBy={need.heldBy}
        label={said}
        description={description}
        seen={seenOf(need)}
        keys={<RowQuickActions need={need} />}
        onOpen={onOpen}
      />
    );
  return (
    <HomeRow
      lead={<CardRowMark card={card} />}
      title={title}
      end={end}
      label={said}
      line={detail ?? undefined}
      description={description}
      onOpen={onOpen}
      data={{ "data-need-row": need.key, "data-held-by": need.heldBy ?? "" }}
      listKey={need.key}
      seen={seenOf(need)}
      className="pl-9 [&>button>span:first-child]:text-ink-3"
    />
  );
}

function fromWords(need: Need, fromOf: FromOf): string {
  if (need.from === "work") return aboutWords(need.work) ?? "";
  if (need.from === "approval") {
    const work = fromOf(need.part.card);
    return work ? (aboutWords(work) ?? "") : "";
  }
  return "";
}
