// window.atlas.signIn and .openSignIn: this computer signing in and out. Main answers in
// main/sign-in.ts.
import type {
  AtlasBridge,
  BrowserSignIn,
  NotForgotten,
  OwnSignIn,
  SignInProvider,
} from "../bridge";
import type { SignInVerdict } from "../../shared/sign-in-verdict";
import { edge, invoke } from "../edge";

declare module "../bridge" {
  interface AtlasBridge {
    /** Open a provider's sign-in page in the user's browser; rejects any other page. `own`: for an
     * app at the user's own address (n8n), the host `connection.start` named for its page. */
    openSignIn(url: string, own?: OwnSignIn): Promise<void>;
    /** Where main's sign-in relay takes a sign-in's return on this computer while Atlas runs on
     * another (main/sign-in-relay.ts): its port, for `connection.start`'s `relay_port`; null where
     * Atlas runs on this computer or Esoteria's server. */
    signInRelay(): Promise<number | null>;
    signIn: {
      /** Asks the server, with this computer's token, whether it takes it; main hears the answer
       * into its one state. */
      check(): Promise<SignInVerdict>;
      /** Signs this computer in through the user's browser (main/browser-sign-in.ts): resolves once
       * the browser brought back its key (saved), the user cancelled or the wait ran out, or the
       * trade failed. */
      start(provider?: SignInProvider): Promise<BrowserSignIn>;
      cancel(): Promise<void>;
      /** Signs this computer out: a meeting still recording stops, and it and the recordings
       * waiting go to the user's Atlas first, for a while; then its key ends there, its device
       * line stops and its token is forgotten here. While the app uses another computer's Atlas,
       * this computer's own token set aside is deleted from this computer, and stays good at its
       * own Atlas for the computers that share it. */
      signOut(): Promise<void>;
      /** Deletes what the user signing out left on this computer outside the window's owners: the
       * Glances and meeting recordings waiting to be sent, every page's browser storage and cache,
       * the desktop's log and crash reports not yet sent. Each part goes whatever became of the
       * others; resolves with the parts that couldn't. Asked again, it finds nothing more. Only a
       * Sign out pressed on this computer asks. */
      forget(): Promise<readonly NotForgotten[]>;
      /** Opens Atlas again, signed out; a ready update installs on the way. */
      reopen(): Promise<void>;
    };
  }
}

export const openSignInEdge = edge("openSignIn", invoke("atlas:open-sign-in", 2));
export const signInRelayEdge = edge("signInRelay", invoke("atlas:sign-in-relay"));

/** Opens Atlas again: signIn's, which grants asks on too (edges/grants.ts). */
export const reopen = invoke<NonNullable<AtlasBridge["signIn"]>["reopen"]>("atlas:reopen");

export const signInEdge = edge("signIn", {
  check: invoke("atlas:sign-in"),
  start: invoke("atlas:sign-in-start", 1),
  cancel: invoke("atlas:sign-in-cancel"),
  signOut: invoke("atlas:sign-out"),
  forget: invoke("atlas:sign-out-forget"),
  reopen,
});
