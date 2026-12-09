// Welcome's Connect to Atlas on another computer.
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
        A Mac mini, Linux box or server on your network or Tailscale. Your chats, what Atlas knows
        and your connections stay on that computer.
      </p>
      <div className="flex w-full max-w-[460px] flex-col gap-3 rounded-[14px] border border-hair-2 bg-paper-2 p-5 text-left shadow-(--shadow-card)">
        <p className="m-0 text-meta text-ink-2">
          Run{" "}
          <code className="rounded-[6px] bg-paper-3 px-1.5 py-0.5 font-mono text-faint text-ink">
            atlas connect
          </code>{" "}
          on that computer and paste the code below.
        </p>
        <ConnectByCode takesFocus className="w-full" />
      </div>
      <Button variant="quiet" onClick={() => navigator.go("signedOut")}>
        Back
      </Button>
    </TakeoverFrame>
  );
}
