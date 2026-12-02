// Sets of card kinds, each read from the engine's facts about every kind (`KIND_FACTS` in the
// generated contract, from atlas.card_kinds), so the app writes no set of kinds of its own.
import { type ApprovalKind, type CardKindFacts, KIND_FACTS } from "../../../contract/generated";

const isKind = (key: string): key is ApprovalKind => Object.hasOwn(KIND_FACTS, key);

/** Every kind the engine has. */
const KINDS: readonly ApprovalKind[] = Object.keys(KIND_FACTS).filter(isKind);

/** The kinds whose facts pass `test`, such as `(facts) => facts.family === "draft"`. */
export const kindsWhere = (test: (facts: CardKindFacts) => boolean): ReadonlySet<ApprovalKind> =>
  new Set(KINDS.filter((kind) => test(KIND_FACTS[kind])));
