// The fake engine's business address: none saved until a test or the user saves one, spaces
// collapsed.
import type { BusinessAddress } from "../../src/contract/generated";
import type { FakeEngine } from "./fake-engine";

export class FakeBusinessAddress {
  /** What `rep.business_address` answers; null until saved. allow-word: rep */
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
