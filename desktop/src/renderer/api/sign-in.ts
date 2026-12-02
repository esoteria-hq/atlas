// Whether the user's server takes this computer's sign-in, and how far Atlas is out of reach, both
// through main (main/sign-in.ts), which keeps the one connection state the tray reads too.
import type {
  AtlasBridge,
  ConnectionState,
  PlanVerdict,
  Reach,
  SignInVerdict,
} from "../../preload/bridge";

export type { PlanVerdict, Reach, SignInVerdict };

/** Main's side of reaching Atlas, as the window's reach store uses it, with whether this window
 * is on screen, which sets how often it checks. */
export interface MainReach
  extends
    Pick<AtlasBridge["reach"], "onChange" | "report">,
    Pick<AtlasBridge["mainWindow"], "isShown" | "onShown"> {
  now(): Promise<Reach>;
  check(): Promise<SignInVerdict>;
}

/** Main's reach over `window.atlas`: a check main couldn't make counts as the server not reached,
 * and a state it couldn't say is not known yet. */
export function mainReach(): MainReach {
  const { reach, signIn, mainWindow } = window.atlas;
  return {
    isShown: () => mainWindow.isShown().catch(() => true),
    onShown: (listener) => mainWindow.onShown(listener),
    now: () => reach.now().catch((): Reach => "unknown"),
    onChange: (listener) => reach.onChange(listener),
    report: (state: ConnectionState) => reach.report(state),
    check: () => signIn.check().catch((): SignInVerdict => "unreachable"),
  };
}
