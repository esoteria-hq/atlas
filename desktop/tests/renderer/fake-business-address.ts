// The fake engine's business address (rep.business_address, rep.save_business_address): none
// saved until a test or the rep saves one, kept as the engine keeps it (spaces collapsed).
import type { BusinessAddress } from "../../src/contract/generated";
import type { FakeEngine } from "./fake-engine";

export class FakeBusinessAddress {
  /** What `rep.business_address` answers; null until saved. */
  saved: BusinessAddress | null = null;

  readonly handlers: Pick<
    FakeEngine["handlers"],
    "rep.business_address" | "rep.save_business_address"
  > = {
    "rep.business_address": (_params, { answer }) =>
      answer({ business_address: this.saved && structuredClone(this.saved) }),
    "rep.save_business_address": ({ company, address }, { answer }) => {
      const kept = (words: string) => words.replace(/\s+/g, " ").trim();
      this.saved = { company: kept(company), address: kept(address) };
      answer(structuredClone(this.saved));
    },
  };
}
