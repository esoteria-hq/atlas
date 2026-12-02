// The fake engine's side of Atlas's own service (Stackless; fake-engine.ts builds on it, and it on
// the approval cards' side, fake-approval-cards-engine.ts): the rep's Atlas balance, their Atlas
// mailboxes and a Quote card's months for them, their business address, and the notes they send
// Esoteria with Tell us, with the methods that answer for them.
import { FakeAtlasBalance } from "./fake-atlas-balance";
import { FakeAtlasMailboxes } from "./fake-atlas-mailboxes";
import { FakeBusinessAddress } from "./fake-business-address";
import { FakeFeedback } from "./fake-feedback";
import { FakeApprovalCardsEngine } from "./fake-approval-cards-engine";

export abstract class FakeStacklessEngine extends FakeApprovalCardsEngine {
  /** The rep's Atlas balance, as balance.read answers it: the testing grant until a test says. */
  readonly atlasBalance = new FakeAtlasBalance();
  /** The rep's Atlas mailboxes, and a Quote card's months for them (fake-atlas-mailboxes.ts). */
  readonly atlasMailboxes = new FakeAtlasMailboxes(this);
  /** The rep's business address, as Settings → Account reads and saves it. */
  readonly businessAddress = new FakeBusinessAddress();
  /** The notes the user sent Esoteria with Tell us (fake-feedback.ts). */
  readonly feedback = new FakeFeedback();

  /** The methods about connections and about Atlas's own service, as the engine answers them. */
  protected readonly ownHandlers = {
    ...this.connectionHandlers,
    ...this.atlasBalance.handlers,
    ...this.atlasMailboxes.handlers,
    ...this.businessAddress.handlers,
    ...this.feedback.handlers,
  };
}
