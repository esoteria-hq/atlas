// Where should Atlas work? (docs/adr/2026-11-30-the-mac-apps-first-launch-sets-up-a-self-hosted-atlas.md):
// a first launch's choice on a computer that can run Atlas itself, after Welcome's sign-in or its
// skip. On this Mac starts setting Atlas up here (Setting up Atlas on this Mac); In Esoteria's
// cloud connects this computer with the Esoteria sign-in kept apart and opens Atlas again, as a
// sign-in at Welcome always did. After a skip only On this Mac is open, and Sign in goes back.
import { useQuery } from "@tanstack/react-query";
import { type ReactNode, useId, useState } from "react";
import { esoteriaSignInQuery, selfHosting } from "../../api/self-hosting";
import { Icon, type IconName } from "../../components/icon";
import { TakeoverFrame } from "../../components/takeover";
import { Button } from "../../components/ui/button";
import { attempt } from "../../lib/attempt";
import { cn } from "../../lib/utils";
import { useNavigator } from "../../store/nav";
import { focusOnShow } from "../shell/keep-place";
import { useScreenMeta } from "../shell/screen-meta";

export function WhereAtlasWorks() {
  useScreenMeta({ crumbs: [["Where Atlas works"]] });
  const navigator = useNavigator();
  const signedIn = useQuery(esoteriaSignInQuery()).data === true;
  const [failed, setFailed] = useState(false);
  const [leaving, setLeaving] = useState(false);
  const [firstKey] = useState(focusOnShow);

  const here = () => {
    // Setting up goes on in main; its screen follows it.
    void attempt(selfHosting().setUp());
    navigator.go("settingUpHere");
  };

  const cloud = async () => {
    setLeaving(true);
    setFailed(false);
    const used = await attempt(selfHosting().chooseCloud());
    const reopened = used.ok ? await attempt(window.atlas.signIn.reopen()) : used;
    if (!reopened.ok) {
      setFailed(true);
      setLeaving(false);
    }
  };

  return (
    <TakeoverFrame center>
      <div className="flex flex-col items-center gap-2.5">
        <h1 className="m-0 font-display text-page font-normal">Where should Atlas work?</h1>
        <p className="m-0 max-w-[56ch] text-body text-ink-2">
          Atlas needs somewhere to keep working while you&apos;re away.
        </p>
      </div>
      <div className="grid w-full max-w-[760px] grid-cols-2 gap-4 max-[640px]:grid-cols-1">
        <Place
          icon="computer"
          title="On this Mac"
          note="Sets up in about a minute."
          onChoose={here}
          disabled={leaving}
          keyRef={firstKey}
        >
          Free. Atlas runs here and uses your own Claude or ChatGPT plan, or an AI key. It works
          while this Mac is on.
        </Place>
        <Place
          icon="globe"
          title="In Esoteria's cloud"
          note="Starts with a free week."
          onChoose={() => void cloud()}
          disabled={!signedIn || leaving}
        >
          Atlas works all the time, even with your Mac closed. Its AI is included in your plan.
          Needs your Esoteria account.
        </Place>
      </div>
      {!signedIn && (
        <p className="m-0 text-faint text-ink-3">
          Skipped signing in? Only “On this Mac” is open.{" "}
          <Button variant="link" onClick={() => navigator.go("signedOut")}>
            Sign in
          </Button>{" "}
          to choose the cloud.
        </p>
      )}
      {failed && (
        <p role="alert" className="m-0 text-faint text-ink-3">
          Atlas couldn&apos;t connect to Esoteria&apos;s cloud. Try again.
        </p>
      )}
    </TakeoverFrame>
  );
}

/** One place Atlas can work: a large key with what it means, its title its name. */
function Place({
  icon,
  title,
  note,
  onChoose,
  disabled,
  keyRef,
  children,
}: {
  icon: IconName;
  title: string;
  note: string;
  onChoose: () => void;
  disabled: boolean;
  keyRef?: (target: HTMLElement | null) => void;
  children: ReactNode;
}) {
  const named = useId();
  const told = useId();
  return (
    <button
      type="button"
      data-raw="tile"
      ref={keyRef}
      aria-labelledby={named}
      aria-describedby={told}
      disabled={disabled}
      onClick={onChoose}
      className={cn(
        "flex flex-col gap-2.5 rounded-paper-2 bg-paper-2 p-6 text-left text-ink",
        "shadow-[inset_0_0_0_1px_var(--color-hair-2)] transition-shadow",
        "enabled:hover:shadow-[inset_0_0_0_2px_var(--color-ink)] focus-visible:outline-2 focus-visible:outline-ink",
        "disabled:opacity-50",
      )}
    >
      <span className="flex items-center gap-2.5">
        <Icon name={icon} size="m" />
        <span id={named} className="text-body font-bold">
          {title}
        </span>
      </span>
      <span id={told} className="flex flex-col gap-2.5">
        <span className="text-meta text-ink-2">{children}</span>
        <span className="text-faint text-ink-3">{note}</span>
      </span>
    </button>
  );
}
