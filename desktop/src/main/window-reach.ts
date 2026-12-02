// The main window's side of main's one connection state (shared/reach.ts): the window owns its
// chat socket (docs/adr/2026-10-09-the-renderer-owns-the-chat-socket.md) and reports each move of
// it here, and main tells the window the state it keeps, which the tray reads too.
import type { WebContents } from "electron";
import { isConnectionState } from "../shared/chat-socket";
import { answer } from "./answer";
import { reachEdge } from "../preload/edges/reach";
import type { SignInState } from "./sign-in";
import { fromMainWindow, sendToMainWindow } from "./windows";

export function followWindowSocket(signIn: SignInState): void {
  answer(reachEdge, {
    now: () => signIn.reach,
  });
  signIn.onReach((reach) => sendToMainWindow(reachEdge.part.onChange, reach));
  // A page that goes (closed or crashed) takes its socket with it; one reloaded reports afresh.
  const followed = new WeakSet<WebContents>();
  answer(reachEdge, {
    report: (event, state: unknown) => {
      if (!fromMainWindow(event.sender) || !isConnectionState(state)) return;
      signIn.windowSocket(state);
      if (followed.has(event.sender)) return;
      followed.add(event.sender);
      const gone = () => signIn.windowSocket("closed");
      event.sender.once("destroyed", gone);
      event.sender.on("render-process-gone", gone);
    },
  });
}
