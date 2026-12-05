// The pages a fake engine follows (pages.changed), named to each socket as it opens and when they
// change.
import type { ChangedPage } from "../../src/contract/generated";
import { type FakeSocket, tellEach } from "./fake-socket";

export class FakePagesChanged {
  /** The pages followed; none, as an engine from before pages.changed, unless a test says so. */
  follows: ChangedPage[] = [];

  constructor(private readonly sockets: readonly FakeSocket[]) {}

  /** A socket opened: it hears first every page followed. */
  opened(socket: FakeSocket): void {
    if (this.follows.length) this.changed(this.follows, [socket]);
  }

  /** What `pages` show changed: pages.changed goes to every open socket. */
  changed(pages: ChangedPage[], sockets: readonly FakeSocket[] = this.sockets): void {
    tellEach(sockets, { type: "pages.changed", payload: { pages } });
  }
}
