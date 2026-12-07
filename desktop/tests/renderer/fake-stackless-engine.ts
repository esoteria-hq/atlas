// The fake engine's side of Atlas's own service: the user's balance, mailboxes, business address
// and Tell us.
import { FakeAtlasBalance } from "./fake-atlas-balance";
import { FakeAtlasMailboxes } from "./fake-atlas-mailboxes";
import { FakeBusinessAddress } from "./fake-business-address";
import { FakeFeedback } from "./fake-feedback";
import { FakeApprovalCardsEngine } from "./fake-approval-cards-engine";

export abstract class FakeStacklessEngine extends FakeApprovalCardsEngine {
  /** The user's Atlas balance, as balance.read answers it: the testing grant until a test says. */
  readonly atlasBalance = new FakeAtlasBalance();
  /** The user's Atlas mailboxes, and a Quote card's months for them (fake-atlas-mailboxes.ts). */
  readonly atlasMailboxes = new FakeAtlasMailboxes(this);
  /** The user's business address, as Settings → Account reads and saves it. */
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
