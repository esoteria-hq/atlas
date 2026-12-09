// The work areas as other places use them: the one table, which area a thing belongs to, its reads.
export {
  type Area,
  type AreaId,
  AREAS,
  areaById,
  areaLabel,
  BUSINESS,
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
