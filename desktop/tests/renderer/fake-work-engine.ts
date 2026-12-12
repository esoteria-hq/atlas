// The fake engine's side of what the Work section starts from (fake-engine.ts builds on it):
// the skills a start rests on, and each work area's starts with the user's pins, with the methods
// that answer for them.
import { FakeApprovalCardsEngine } from "./fake-approval-cards-engine";
import { FakeFeedback } from "./fake-feedback";
import { FakeFilesReach } from "./fake-files-reach";
import { FakeReferences } from "./fake-references";
import { FakeSkills } from "./fake-skills";
import { FakeStarts } from "./fake-starts";
import { FakeWebSearch } from "./fake-web-search";

export abstract class FakeWorkEngine extends FakeApprovalCardsEngine {
  /** The notes the user sent Esoteria with Tell us (fake-feedback.ts). */
  readonly feedback = new FakeFeedback();
  readonly filesReach = new FakeFilesReach();
  /** Saved user references under What Atlas knows (`references.*`). */
  readonly references = new FakeReferences();
  readonly skills = new FakeSkills();
  /** Each work area's starts and the pins (can.list, can.pin, can.unpin). */
  readonly starts = new FakeStarts();
  readonly webSearch = new FakeWebSearch();

  protected readonly ownHandlers = {
    ...this.connectionHandlers,
    ...this.feedback.handlers,
    ...this.references.handlers,
  };

  protected readonly workHandlers = {
    ...this.filesReach.handlers,
    ...this.skills.handlers,
    ...this.starts.handlers,
    ...this.webSearch.handlers,
  };
}
