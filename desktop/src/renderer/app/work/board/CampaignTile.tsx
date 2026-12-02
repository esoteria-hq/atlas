// A campaign shown as itself (FIX-SPEC-AREAS 4.2): its funnel. The peek holds three rows, each a
// word, a 4 px bar and a tabular count: People (the track, full width), Sent (ink-3, its share of
// the people) and Replied (ink, its share of the people). A row whose field the engine does not
// send is not drawn; with no people, Sent is the full width and Replied is its share of the sent.
// The meta row: the sales mark, then `Paused`, the pause mark while Atlas is stopped on it, or its
// age. Raised: `<sent> sent · <replied> replied`. It opens its chat. The campaigns are the ones
// under way (started, not finished), newest change first, as round 6's `Under way` listed them.
import type { CampaignView } from "../../../../contract/generated";
import { underWay } from "../../../api/campaigns";
import { Icon } from "../../../components/icon";
import { agoOf } from "../../../lib/time";
import { cn } from "../../../lib/utils";
import { CAMPAIGN, campaignCaption } from "./board-words";
import { BoardTile, PeekFace } from "./Tile";

/** The campaigns under way, newest change first (R163, kept from round 6). */
export function campaignsUnderWay(campaigns: readonly CampaignView[]): CampaignView[] {
  return campaigns.filter(underWay).sort((a, b) => b.updated_at - a.updated_at);
}

/** One funnel row: its word, how full its bar is (0 to 1), its count, and its tone. */
export interface FunnelRow {
  word: string;
  share: number;
  count: number;
  tone: "track" | "sent" | "replied";
}

const clamp = (n: number) => (Number.isFinite(n) ? Math.min(1, Math.max(0, n)) : 0);

/** The funnel's rows from the campaign's progress; a field it does not send draws no row. */
export function funnelOf(progress: CampaignView["progress"]): FunnelRow[] {
  const { people, sent, replied } = progress;
  const rows: FunnelRow[] = [];
  if (people !== undefined)
    rows.push({ word: CAMPAIGN.people, share: 1, count: people, tone: "track" });
  if (sent !== undefined)
    rows.push({
      word: CAMPAIGN.sent,
      share: people !== undefined ? clamp(sent / people) : 1,
      count: sent,
      tone: "sent",
    });
  if (replied !== undefined) {
    const of = people ?? sent;
    rows.push({
      word: CAMPAIGN.replied,
      share: of !== undefined ? clamp(replied / of) : 0,
      count: replied,
      tone: "replied",
    });
  }
  return rows;
}

const BAR = { track: "bg-hair", sent: "bg-ink-3", replied: "bg-ink" } as const;

export function CampaignTile({
  campaign,
  now,
  onOpen,
}: {
  campaign: CampaignView;
  now: number;
  onOpen: () => void;
}) {
  const stopped = campaign.blockers.length > 0;
  const paused = campaign.status === "paused";
  const sent = campaign.progress.sent ?? 0;
  const replied = campaign.progress.replied ?? 0;
  const caption = campaignCaption(sent, replied);
  const age = agoOf(campaign.updated_at * 1000, new Date(now));
  return (
    <BoardTile
      tile="campaign"
      id={campaign.id}
      label={campaign.plan.name}
      description={[caption, stopped ? CAMPAIGN.stopped : null, paused ? CAMPAIGN.paused : null]
        .filter(Boolean)
        .join(", ")}
      caption={caption}
      onOpen={onOpen}
    >
      <PeekFace
        title={campaign.plan.name}
        meta={
          <>
            <Icon name="sales" size="xs" className="size-3.5" />
            {paused ? (
              <span data-campaign-state="paused">{CAMPAIGN.paused}</span>
            ) : stopped ? (
              // The pause mark at the mark's own 14 px, then its age (E-4).
              <>
                <span data-campaign-state="stopped" className="inline-flex text-ink">
                  <Icon name="pause" size="xs" className="size-3.5" />
                </span>
                <span>{age}</span>
              </>
            ) : (
              <span>{age}</span>
            )}
          </>
        }
      >
        {funnelOf(campaign.progress).map((row) => (
          <span key={row.word} data-funnel={row.tone} className="flex items-center gap-2">
            <span className="w-11 flex-none">{row.word}</span>
            <span className="relative h-1 min-w-0 flex-1 rounded-full bg-paper-3">
              <span
                data-bar=""
                data-share={Math.round(row.share * 1000) / 1000}
                style={{ transform: `scaleX(${Math.round(row.share * 1000) / 1000})` }}
                className={cn("absolute inset-0 origin-left rounded-full", BAR[row.tone])}
              />
            </span>
            <span className="w-8 flex-none text-right text-ink tabular-nums">{row.count}</span>
          </span>
        ))}
      </PeekFace>
    </BoardTile>
  );
}
