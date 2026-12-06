// The work areas as other places use them (FIX-SPEC-R6 S1 to S4, S23): the one table, which area
// a thing belongs to, and an area's share of what the window reads.
export {
  type Area,
  type AreaId,
  AREAS,
  areaById,
  areaLabel,
  DRAWN,
  isAreaId,
  type ListedStarter,
  type Starter,
  startersFor,
} from "./areas";
export {
  areaOfAct,
  areaOfConnector,
  areaOfNeed,
  areaOfSuggestion,
  needsIn,
  stoppedIn,
} from "./area-of";
export { areaMoney } from "./area-money";
export { startsQuery, useEveryAreaStarts } from "./area-starts";
export { useArea, useAreaNeeds, useAreas } from "./use-area";
export { useStartStarter } from "./start";
export { needsApp } from "./work-words";
