// The Rolodex's CSV upload behind the fake engine, answering as the engine does
// (rolodex.upload_csv: each file kept in `uploads`, answered with `csvRead` or refused in
// `csvRefusal`'s words), and the rolodex.changed event it sends. The Rolodex's pages are
// fake-rolodex-pages.ts; LinkedIn's file is fake-linkedin.ts.
import {
  RPC_ERROR_CODES,
  type ProfileEventFrame,
  type RolodexUploadCsvParams,
  type RolodexUploadCsvResult,
  type RpcFailure,
  type RpcMethods,
} from "../../src/contract/generated";
import type { FakeSocket } from "./fake-socket";

export interface Answering<M extends keyof RpcMethods> {
  answer(result: RpcMethods[M]["result"]): void;
  refuse(error: RpcFailure["error"]): void;
}

export type Answers<Method extends keyof RpcMethods> = {
  [M in Method]: (params: RpcMethods[M]["params"], exchange: Answering<M>) => void;
};

export const invalid = (message: string) => ({ code: RPC_ERROR_CODES.INVALID_PARAMS, message });

export class FakeRolodex {
  /** Every CSV the desktop sent, as it sent it. */
  readonly uploads: RolodexUploadCsvParams[] = [];
  /** What the next CSV landed; nothing at all until a test says. */
  csvRead: RolodexUploadCsvResult = { rows: 0 };
  /** Set, the words the engine refuses the next CSV in. */
  csvRefusal: string | null = null;

  /** The Rolodex changed (Atlas wrote a page, the user undid a change): `rolodex.changed` goes to
   * every socket still open, as the engine sends it to each that has read the Rolodex. */
  changed(sockets: readonly FakeSocket[]): void {
    const frame: ProfileEventFrame = {
      jsonrpc: "2.0",
      method: "event",
      params: { type: "rolodex.changed", payload: {} },
    };
    for (const socket of sockets) socket.deliver(frame);
  }

  readonly answers: Answers<"rolodex.upload_csv"> = {
    "rolodex.upload_csv": (params, { answer, refuse }) => {
      this.uploads.push(structuredClone(params));
      if (this.csvRefusal) return refuse(invalid(this.csvRefusal));
      answer(structuredClone(this.csvRead));
    },
  };
}
