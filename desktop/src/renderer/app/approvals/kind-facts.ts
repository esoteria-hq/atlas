// Sets of card kinds, each read from the engine's facts about every kind (`KIND_FACTS`).
import { type ApprovalKind, type CardKindFacts, KIND_FACTS } from "../../../contract/generated";

const isKind = (key: string): key is ApprovalKind => Object.hasOwn(KIND_FACTS, key);

const KINDS: readonly ApprovalKind[] = Object.keys(KIND_FACTS).filter(isKind);

export const kindsWhere = (test: (facts: CardKindFacts) => boolean): ReadonlySet<ApprovalKind> =>
  new Set(KINDS.filter((kind) => test(KIND_FACTS[kind])));
