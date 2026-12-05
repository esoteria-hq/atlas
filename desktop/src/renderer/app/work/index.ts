// The work areas as other places use them: the one table, which area a thing belongs to, its reads.
export {
  type Area,
  type AreaId,
  AREAS,
  areaById,
  areaLabel,
  DRAWN,
  isAreaId,
  type ListedStarter,
  MORE_ROW,
  type Starter,
  startersFor,
} from "./areas";
export {
  areaOfAct,
  areaOfCard,
  areaOfConnector,
  areaOfFile,
  areaOfNeed,
  areaOfSuggestion,
  areaOfWork,
  stoppedIn,
} from "./area-of";
export { areaMoney } from "./area-money";
export { useArea, useStoppedIn } from "./use-area";
export { useStartStarter } from "./start";
export { needsApp } from "./work-words";
