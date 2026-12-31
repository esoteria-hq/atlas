// The one live figure on an area's card on the Work page, from what the app already has: Sales'
// open deals, Operations' open items, Marketing's pieces (else what Atlas wrote for it, else the
// channels it can post to), the money Atlas found for Finance. The
// money apps are never asked here (docs/adr/2026-11-18-the-round-never-reads-money-apps.md). Null
// where there is nothing true to say.
import { useQuery } from "@tanstack/react-query";
import { useConnectors } from "../../api/connectors";
import { useDocuments } from "../../api/documents";
import { useEngine } from "../../api/engine-context";
import { useFinancial } from "../../api/financial";
import { useOpenItems } from "../../api/open-items";
import { allPublishedQuery } from "../../api/published-files";
import { useListRows } from "../../api/rolodex-pages";
import { andList, fmtAmount } from "../rolodex";
import { areaMoney } from "./area-money";
import type { AreaId } from "./areas";
import { BOARD_ROWS } from "./board/AreaBoard";
import { dealsOf, type DealRow, ofCategory } from "./board/board-data";
import { readsOf } from "./board/reads-of";
import { moneyMeans } from "./work-words";
import { preciseMoney } from "../../../shared/money";

interface AreaFigureSaid {
  value: string;
  word: string;
}

/** Open deals added up in each currency, the largest first, never across them. */
export function dealsSaid(rows: readonly Pick<DealRow, "deal">[]): AreaFigureSaid | null {
  const sums = new Map<string, number>();
  for (const { deal } of rows)
    sums.set(deal.currency, (sums.get(deal.currency) ?? 0) + deal.amount);
  const [first, ...rest] = [...sums]
    .sort(([, a], [, b]) => b - a)
    .map(([currency, amount]) => fmtAmount(amount, currency));
  if (!first) return null;
  const deals = rows.length === 1 ? "1 open deal" : `${rows.length} open deals`;
  return { value: first, word: rest.length ? `and ${andList(rest)} in ${deals}` : `in ${deals}` };
}

const NONE = { rows: [], count: 0 } as const;

export function useAreaFigure(area: AreaId): AreaFigureSaid | null {
  const pipeline = useListRows("pipeline", BOARD_ROWS).data ?? NONE;
  const open = useOpenItems(area === "operations").data?.total ?? 0;
  const files = useQuery(allPublishedQuery(useEngine())).data?.files ?? [];
  const documents = useDocuments().data?.documents ?? [];
  const connectors = useConnectors().data?.connectors ?? [];
  const found = useFinancial();
  if (area === "sales") {
    // Past the rows read, a sum would be short: the people are counted instead.
    if (pipeline.count > pipeline.rows.length)
      return { value: String(pipeline.count), word: "in the pipeline" };
    return dealsSaid(dealsOf(pipeline.rows, 0, undefined));
  }
  if (area === "operations")
    return open > 0 ? { value: String(open), word: open === 1 ? "open item" : "open items" } : null;
  if (area === "marketing") {
    const made = new Set(
      files.filter((file) => file.area === "marketing").map((file) => file.version_of ?? file.id),
    ).size;
    if (made > 0) return { value: String(made), word: made === 1 ? "piece made" : "pieces made" };
    const reads = readsOf({ id: "marketing" }, documents).length;
    if (reads > 0)
      return { value: String(reads), word: reads === 1 ? "read written" : "reads written" };
    const channels = ofCategory(connectors, "marketing").filter((app) => app.status === "on");
    return channels.length > 0
      ? {
          value: String(channels.length),
          word: channels.length === 1 ? "channel connected" : "channels connected",
        }
      : null;
  }
  const money = areaMoney(found);
  const [first] = money?.figures ?? [];
  if (!money || !first || money.figures.length > 1) return null;
  return {
    value: preciseMoney(first.amount_cents, first.currency),
    word: `${moneyMeans(first.book, money.realized)}, all areas`,
  };
}
