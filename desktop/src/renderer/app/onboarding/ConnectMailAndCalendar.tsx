// Connect your mail and calendar (docs/adr/2026-12-05-welcome-has-one-key-and-onboarding-offers-the-mail.md):
// onboarding's offer, on a Self-hosted Atlas, of the one connection most of Atlas's work hangs on:
// Google or Microsoft where Esoteria's built-in desktop app signs in to them, or already connected.
// Each row's Connect is the sign-in a chat's Connect card and Connectors start (`useSignInHere`); a
// connected row says Connected and as whom, however it was connected. Not now and Next both go on,
// keeping nothing.
import { useState } from "react";
import { ProviderMark } from "../../components/provider-mark";
import { TakeoverFoot, TakeoverFrame } from "../../components/takeover";
import { Button } from "../../components/ui/button";
import { Chip } from "../../components/ui/chip";
import { useEngineComputer, useSelfHosted } from "../../api/self-hosted";
import { ChoiceRow } from "../first-launch";
import { useSignInHere } from "../cards/use-sign-in-here";
import { NoticeDrawer, SignInProblemNote } from "../connectors";
import { MemoryImportDrawer } from "../memory";
import { OnboardingProgress } from "./OnboardingProgress";
import type { MailOffer, MailProvider, PageProgress } from "./steps";

const WORDS: Record<MailProvider, { name: string; brings: string }> = {
  google: { name: "Google", brings: "Gmail and Google Calendar" },
  microsoft: { name: "Microsoft", brings: "Outlook mail and calendar" },
};

export function ConnectMailAndCalendar({
  offers,
  onNext,
  progress,
}: {
  offers: readonly MailOffer[];
  onNext: () => void;
  progress?: PageProgress | undefined;
}) {
  const selfHosted = useSelfHosted();
  const computer = useEngineComputer();
  const destination = selfHosted ? computer : "Atlas Cloud";
  const anyConnected = offers.some((offer) => offer.connected);
  const [importingMemory, setImportingMemory] = useState(false);
  return (
    <TakeoverFrame
      center
      foot={
        <TakeoverFoot
          left={<OnboardingProgress progress={progress} />}
          next={onNext}
          nextLabel={anyConnected ? "Continue" : "Skip for now"}
        />
      }
    >
      <div className="flex flex-col items-center gap-2">
        <h1 className="m-0 font-display text-page font-normal">Connect your mail and calendar</h1>
        <p className="m-0 max-w-[52ch] text-body text-ink-2">
          Atlas reads them to find the emails and meetings that need you.
        </p>
      </div>
      <ul
        aria-label="Mail and calendar"
        className="m-0 flex w-full max-w-[540px] list-none flex-col overflow-hidden rounded-[14px] bg-paper-2 p-0 shadow-(--shadow-card)"
      >
        {offers.map((offer) => (
          <MailRow key={offer.provider} offer={offer} />
        ))}
      </ul>
      <p className="m-0 text-faint text-ink-3">
        Signing in goes straight to Google or Microsoft and back to {destination}.
      </p>
      <Button variant="ghost" size="sm" onClick={() => setImportingMemory(true)}>
        Import memory from ChatGPT, Claude, or Grok
      </Button>
      {importingMemory && <MemoryImportDrawer onClose={() => setImportingMemory(false)} />}
    </TakeoverFrame>
  );
}

function MailRow({ offer }: { offer: MailOffer }) {
  const { name, brings } = WORDS[offer.provider];
  const signIn = useSignInHere(offer.provider, name);
  const mark = <ProviderMark provider={offer.provider} />;
  if (offer.connected)
    return (
      <ChoiceRow mark={mark} title={name} says={offer.account ?? brings} ready>
        <Chip tone="ok">Connected</Chip>
      </ChoiceRow>
    );
  if (signIn.waiting)
    return (
      <ChoiceRow
        mark={mark}
        title={name}
        says={
          <span role="status" className="working">
            {[`Sign in to ${name} in your browser.`, signIn.hint].filter(Boolean).join(" ")}
          </span>
        }
      >
        <Button size="sm" variant="quiet" onClick={signIn.reopen}>
          Reopen
        </Button>
      </ChoiceRow>
    );
  return (
    <ChoiceRow
      mark={mark}
      title={name}
      says={brings}
      open={!!signIn.problem}
      drawer={signIn.problem ? <SignInProblemNote problem={signIn.problem} /> : undefined}
    >
      <Button
        size="sm"
        variant="quiet"
        aria-label={`Connect ${name}`}
        onClick={() => void signIn.start()}
      >
        Connect
      </Button>
      {signIn.asking && (
        <NoticeDrawer c={signIn.asking} onAgree={signIn.agree} onBack={signIn.back} />
      )}
    </ChoiceRow>
  );
}
