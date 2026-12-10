// Whole-disk chat file reach for Settings › Auto-review in renderer tests.
import type { FilesReach, RpcMethods } from "../../src/contract/generated";

type Method = "files_reach.get" | "files_reach.set";
type Handlers = {
  [M in Method]: (
    params: RpcMethods[M]["params"],
    exchange: {
      answer(result: RpcMethods[M]["result"]): void;
      refuse(error: { code: number; message: string }): void;
    },
  ) => void;
};

export class FakeFilesReach {
  state: FilesReach = { available: false, whole_disk: false, computer: null };

  readonly handlers: Handlers = {
    "files_reach.get": (_params, { answer }) => answer({ ...this.state }),
    "files_reach.set": ({ whole_disk }, { answer, refuse }) => {
      if (!this.state.available) {
        refuse({ code: -32602, message: "Whole-disk chat file reach is unavailable here." });
        return;
      }
      this.state = { ...this.state, whole_disk };
      answer({ ...this.state });
    },
  };
}
