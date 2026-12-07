// The fake engine's side of what the Work section starts from (fake-engine.ts builds on it, and it
// on Atlas's own service, fake-stackless-engine.ts): the skills a start rests on, and each work
// area's starts with the user's pins, with the methods that answer for them.
import { FakeSkills } from "./fake-skills";
import { FakeStacklessEngine } from "./fake-stackless-engine";
import { FakeStarts } from "./fake-starts";

export abstract class FakeWorkEngine extends FakeStacklessEngine {
  readonly skills = new FakeSkills();
  /** Each work area's starts and the pins (can.list, can.pin, can.unpin). */
  readonly starts = new FakeStarts();

  protected readonly workHandlers = { ...this.skills.handlers, ...this.starts.handlers };
}
