// The stores' one way to change their state: set the parts a change returns, keep the rest.
import type { WritableAtom } from "nanostores";

/** A function that applies a change to `store`: the fields it returns replace those in the state. */
export const updater =
  <State extends object>(store: WritableAtom<State>) =>
  (change: (state: State) => Partial<State>): void =>
    store.set({ ...store.get(), ...change(store.get()) });
