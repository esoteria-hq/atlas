// What a Canvas may say to the window showing it: a reply, a picked block, a routine or action
// ask, or scroll position.

export const REPLY_MOST = 300;

export const PICKED_MOST = 300;

export interface Picked {
  at: string;
  block: string;
  row: number | null;
  text: string;
}

export type HostMessage =
  | { readonly kind: "reply"; readonly text: string }
  | ({ readonly kind: "selection" } & Picked)
  | { readonly kind: "open_link"; readonly url: string }
  | { readonly kind: "run_routine"; readonly routineId: string; readonly label: string }
  | {
      readonly kind: "propose_action";
      readonly label: string;
      readonly action: string;
      readonly prompt: string;
      readonly summary?: string;
    }
  | { readonly kind: "scroll"; readonly y: number };

let send: (message: HostMessage) => void = () => {};
let sharedCanvas = false;

export function connectHost(to: (message: HostMessage) => void): void {
  send = to;
}

export function tellHost(message: HostMessage): void {
  send(message);
}

export function setSharedCanvas(shared: boolean): void {
  sharedCanvas = shared;
}

export function isSharedCanvas(): boolean {
  return sharedCanvas;
}
