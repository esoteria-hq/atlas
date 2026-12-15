// A campaign shown as itself: its funnel of people, sent and replied; it opens its chat.
import type { CampaignView } from "../../../../contract/generated";
import { underWay } from "../../../api/campaigns";
import { Icon } from "../../../components/icon";
import { agoOf } from "../../../lib/time";
import { cn } from "../../../lib/utils";
import { CAMPAIGN, campaignCaption } from "./board-words";
import { BoardTile, PeekFace } from "./Tile";

export function campaignsUnderWay(campaigns: readonly CampaignView[]): CampaignView[] {
  return campaigns.filter(underWay).sort((a, b) => b.updated_at - a.updated_at);
}

/** One funnel row; `share` is how full its bar is, 0 to 1. */
export interface FunnelRow {
  word: string;
  share: number;
  count: number;
  tone: "track" | "sent" | "replied";
}

const clamp = (n: number) => (Number.isFinite(n) ? Math.min(1, Math.max(0, n)) : 0);

/** A field the progress doesn't send draws no row. */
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
  const replyPct = sent > 0 ? Math.round((replied / sent) * 1000) / 10 : null;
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
              <>
                <span data-campaign-state="stopped" className="inline-flex text-ink">
                  <Icon name="pause" size="xs" className="size-3.5" />
                </span>
                <span>{age}</span>
              </>
            ) : (
              <span>{age}</span>
            )}
            {replyPct !== null && (
              <span
                data-campaign-reply-rate=""
                className="ml-auto rounded-md bg-paper-3 px-1.5 py-0.5 text-label leading-none font-medium text-ink tabular-nums"
              >
                {replyPct}% reply
              </span>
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
