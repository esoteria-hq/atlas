// The apps on the user's Mac they always allow Atlas to use, as the engine serves them to
// Settings › Auto-review (mac_app_grants.list, mac_app_grants.remove): the ones a test seeds
// (`allow`), listed by name, with the computer whose apps they are (`computer`: none where no Mac or
// Windows app is the user's); removing one Atlas doesn't always use is refused, as the engine does.
import type { AppsComputer, MacAppGrant, RpcMethods } from "../../src/contract/generated";

type Method = "mac_app_grants.list" | "mac_app_grants.remove";
type Handlers = {
  [M in Method]: (
    params: RpcMethods[M]["params"],
    exchange: {
      answer(result: RpcMethods[M]["result"]): void;
      refuse(error: { code: number; message: string }): void;
    },
  ) => void;
};

const INVALID_PARAMS = -32602;

export class FakeMacAppGrants {
  apps: MacAppGrant[] = [];
  computer: AppsComputer | null = "Mac";
  /** How many times Settings read the list. */
  reads = 0;
  /** Each app the user removed, by bundle id. */
  readonly removed: string[] = [];

  /** The user pressed Always allow for `app`. */
  allow(app: string, bundleId: string): void {
    this.apps.push({ app, bundle_id: bundleId, granted_at: 1_791_550_000 });
  }

  private listed() {
    return {
      apps: [...this.apps].sort((a, b) => a.app.localeCompare(b.app)),
      computer: this.computer,
    };
  }

  readonly handlers: Handlers = {
    "mac_app_grants.list": (_params, { answer }) => {
      this.reads += 1;
      answer(this.listed());
    },
    "mac_app_grants.remove": ({ bundle_id }, { answer, refuse }) => {
      if (!this.apps.some((each) => each.bundle_id === bundle_id)) {
        refuse({
          code: INVALID_PARAMS,
          message: "Atlas doesn't always use that app: there's nothing to remove.",
        });
        return;
      }
      this.apps = this.apps.filter((each) => each.bundle_id !== bundle_id);
      this.removed.push(bundle_id);
      answer(this.listed());
    },
  };
}
