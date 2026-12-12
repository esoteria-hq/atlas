// What a Canvas may say to the window showing it: a reply for the chat, or the place the user
// clicked.

export const REPLY_MOST = 300;

export const PICKED_MOST = 300;

export interface Picked {
  at: string;
  block: string;
  row: number | null;
  text: string;
}

export type HostMessage =
  | { kind: "reply"; text: string }
  | ({ kind: "selection" } & Picked)
  | { kind: "open_link"; url: string };

let send: (message: HostMessage) => void = () => {};

export function connectHost(to: (message: HostMessage) => void): void {
  send = to;
}

export function tellHost(message: HostMessage): void {
  send(message);
}
