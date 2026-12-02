// What a Canvas may say to the window showing it, and nothing else: a reply for the chat, or the
// place in its source the user clicked. The runtime connects it to the frame's parent
// (`runtime.tsx`); outside a frame it goes nowhere.

/** The longest reply a Canvas's button sends into the chat. */
export const REPLY_MOST = 300;

/** The longest words a pick carries of what it showed. */
export const PICKED_MOST = 300;

/** A part of the Canvas the user picked: its block's place and name, the row of it they clicked
 * (a table's, a chart's bar), and the words it showed. */
export interface Picked {
  at: string;
  block: string;
  row: number | null;
  text: string;
}

export type HostMessage = { kind: "reply"; text: string } | ({ kind: "selection" } & Picked);

let send: (message: HostMessage) => void = () => {};

export function connectHost(to: (message: HostMessage) => void): void {
  send = to;
}

export function tellHost(message: HostMessage): void {
  send(message);
}
