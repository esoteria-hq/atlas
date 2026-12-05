// Where the app's Atlas runs, as main says it and Settings › Where Atlas runs and Welcome show it
// (docs/adr/2026-12-05-the-app-connects-to-atlas-on-another-computer-by-a-connect-code.md): this
// computer, another computer the user owns, Esoteria's server, or nowhere yet; and why a connect
// code changed nothing.

/** Where Atlas runs: at this computer's own address; at another computer's, named as its engine
 * names it (null while it doesn't answer), with whether an Atlas is set up here too; on Esoteria's
 * server; or nowhere yet. */
export type AtlasPlace =
  | { readonly on: "this-computer"; readonly address: string }
  | {
      readonly on: "another-computer";
      readonly address: string;
      readonly computer: string | null;
      readonly thisComputerToo: boolean;
    }
  | { readonly on: "esoteria"; readonly address: string }
  | { readonly on: "nowhere" };

/** Why a connect code changed nothing: it isn't one; no Atlas answered at its address; the Atlas
 * there didn't take its key; what answered isn't Atlas; or that Atlas needs a newer app. */
export type ConnectRefusal = "not-a-code" | "unreachable" | "refused" | "not-atlas" | "app-too-old";

/** How connecting by a code ended: the app now connects there (reopen Atlas), or nothing changed,
 * and why, with the address the code named when it named one. */
export type Connected =
  | { readonly ok: true }
  | { readonly ok: false; readonly why: ConnectRefusal; readonly address: string | null };

/** Whether Atlas at this address runs on this computer: its host is a loopback one, any of
 * 127.0.0.0/8, ::1 or localhost, as atlas connect and the installers tell it
 * (tests/this_computer_addresses.json). URL writes an IPv4 host as four numbers and IPv6 at its
 * shortest. */
export function onThisComputer(serverUrl: string): boolean {
  let host: string;
  try {
    host = new URL(serverUrl).hostname;
  } catch {
    return false;
  }
  return host === "localhost" || host === "[::1]" || /^127\.\d+\.\d+\.\d+$/.test(host);
}
