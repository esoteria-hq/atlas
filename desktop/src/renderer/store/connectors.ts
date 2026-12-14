// What the Connectors page keeps while the main window is open: the files handed in.
import { atom } from "nanostores";
import { createContext, use } from "react";

export interface Handed {
  name: string;
  /** When, as a clock: "10:31 am". */
  at: string;
  said: string;
}

export interface ConnectorsStore {
  $handed: ReturnType<typeof atom<Handed[]>>;
  hand(file: Handed): void;
}

export function createConnectorsStore(): ConnectorsStore {
  const $handed = atom<Handed[]>([]);
  return {
    $handed,
    hand: (file) => $handed.set([file, ...$handed.get()]),
  };
}

export const ConnectorsContext = createContext<ConnectorsStore | null>(null);

export function useConnectorsStore(): ConnectorsStore {
  const store = use(ConnectorsContext);
  if (!store) throw new Error("useConnectorsStore outside the main window");
  return store;
}
