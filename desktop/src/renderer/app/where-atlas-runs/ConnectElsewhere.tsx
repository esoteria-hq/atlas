// Welcome's Connect to Atlas on another computer: the connect code's box as a takeover, for a user
// whose Atlas already runs on a computer of theirs. Once it connects, Atlas opens again on that
// Atlas and its onboarding goes on there; this computer sets nothing up.
import { TakeoverFrame } from "../../components/takeover";
import { Button } from "../../components/ui/button";
import { useNavigator } from "../../store/nav";
import { useScreenMeta } from "../shell/screen-meta";
import { ConnectByCode } from "./ConnectByCode";

export function ConnectElsewhere() {
  useScreenMeta({ crumbs: [["Connect"]] });
  const navigator = useNavigator();
  return (
    <TakeoverFrame center>
      <h1 className="m-0 font-display text-page font-normal">
        Connect to Atlas on another computer
      </h1>
      <p className="m-0 max-w-[52ch] text-body text-ink-2">
        A Mac mini, Linux box or server on your network or Tailscale. On it, run atlas connect and
        paste the code here. Your chats, what Atlas knows and your connections stay on that
        computer.
      </p>
      <ConnectByCode takesFocus className="w-full max-w-[460px]" />
      <Button variant="quiet" onClick={() => navigator.go("signedOut")}>
        Back
      </Button>
    </TakeoverFrame>
  );
}
