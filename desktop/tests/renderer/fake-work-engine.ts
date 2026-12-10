// The fake engine's side of what the Work section starts from (fake-engine.ts builds on it, and it
// on Atlas's own service, fake-stackless-engine.ts): the skills a start rests on, and each work
// area's starts with the user's pins, with the methods that answer for them.
import { FakeFilesReach } from "./fake-files-reach";
import { FakeSkills } from "./fake-skills";
import { FakeStacklessEngine } from "./fake-stackless-engine";
import { FakeStarts } from "./fake-starts";
import { FakeWebSearch } from "./fake-web-search";

export abstract class FakeWorkEngine extends FakeStacklessEngine {
  readonly filesReach = new FakeFilesReach();
  readonly skills = new FakeSkills();
  /** Each work area's starts and the pins (can.list, can.pin, can.unpin). */
  readonly starts = new FakeStarts();
  readonly webSearch = new FakeWebSearch();

  protected readonly workHandlers = {
    ...this.filesReach.handlers,
    ...this.skills.handlers,
    ...this.starts.handlers,
    ...this.webSearch.handlers,
  };
}
