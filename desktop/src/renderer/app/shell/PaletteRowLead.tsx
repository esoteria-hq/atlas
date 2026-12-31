// The picture that leads a result in the palette.
import { DayLeaf, Face } from "../../components/face";
import { lightOfIcon } from "../../components/icon-light";
import { AppPlate } from "../approvals/app-logo";
import { Plate } from "../../components/plate";
import { useNow } from "../../lib/use-now";
import { useRepZone } from "../../api/settings";
import { dayOf } from "../../lib/day-clock";
import { initials } from "../rolodex/people-words";
import type { PaletteRow } from "./palette-rows";

function TodayLeaf() {
  const now = dayOf(useNow(60_000), useRepZone());
  return (
    <DayLeaf
      day={String(now.getDate())}
      over={now.toLocaleDateString("en-US", { weekday: "short" })}
    />
  );
}

/** What a result is, seen before it is read: a person's face, a meeting's day, else its
 * engraving. */
export function RowLead({ row }: { row: PaletteRow }) {
  if (row.group === "People") return <Face name={row.label} initials={initials(row.label)} />;
  if (row.group === "Meetings") {
    return <TodayLeaf />;
  }
  const waits = row.group === "Needs you";
  if (typeof row.icon !== "string") {
    const { logo, icon } = row.icon;
    return <AppPlate id={logo} light={lightOfIcon(icon) ?? "lake"} deep={waits} small />;
  }
  return <Plate icon={row.icon} tone={waits ? "ink" : "paper"} />;
}
