// Where the app's Atlas runs, and why a connect code changed nothing
// (docs/adr/2026-12-05-the-app-connects-to-atlas-on-another-computer-by-a-connect-code.md).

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

/** A saved remote self-hosted Atlas computer, shown in Settings › Where Atlas runs without its
 * token. */
export interface SavedComputer {
  readonly serverUrl: string;
  readonly computer: string | null;
  readonly active: boolean;
}

/** Whether Atlas at this address runs on this computer: its host, as written, is a loopback one,
 * any of 127.0.0.0/8 as four plain numbers, ::1 or localhost, as atlas connect and the installers
 * tell it (tests/this_computer_addresses.json). URL would read 127.1, one number, hex, leading
 * zeros or a trailing dot as 127.0.0.1 where the others don't, so an IPv4 host or a name counts
 * only as URL already writes it. */
export function onThisComputer(serverUrl: string): boolean {
  let host: string;
  try {
    host = new URL(serverUrl).hostname;
  } catch {
    return false;
  }
  if (host === "[::1]") return true;
  const written = /^[a-z][a-z\d+.-]*:\/\/(?:[^@/?#]*@)?([^:/?#]*)/i.exec(serverUrl)?.[1];
  return (
    written?.toLowerCase() === host && (host === "localhost" || /^127\.\d+\.\d+\.\d+$/.test(host))
  );
}
