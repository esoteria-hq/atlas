// Connect your mail and calendar (docs/adr/2026-12-05-welcome-has-one-key-and-onboarding-offers-the-mail.md):
// onboarding's offer, on a Self-hosted Atlas, of the one connection most of Atlas's work hangs on:
// Google or Microsoft where Esoteria's built-in desktop app signs in to them, or already connected.
// Each row's Connect is the sign-in a chat's Connect card and Connectors start (`useSignInHere`); a
// connected row says Connected and as whom, however it was connected. Not now and Next both go on,
// keeping nothing.
import { ProviderMark } from "../../components/provider-mark";
import { TakeoverFoot, TakeoverFrame } from "../../components/takeover";
import { Button } from "../../components/ui/button";
import { Chip } from "../../components/ui/chip";
import { useEngineComputer } from "../../api/self-hosted";
import { ChoiceRow } from "../first-launch";
import { useSignInHere } from "../cards/use-sign-in-here";
import { NoticeDrawer } from "../connectors";
import type { MailOffer, MailProvider } from "./steps";

const WORDS: Record<MailProvider, { name: string; brings: string }> = {
  google: { name: "Google", brings: "Gmail and Google Calendar" },
  microsoft: { name: "Microsoft", brings: "Outlook mail and calendar" },
};

export function ConnectMailAndCalendar({
  offers,
  onNext,
}: {
  offers: readonly MailOffer[];
  onNext: () => void;
}) {
  const computer = useEngineComputer();
  return (
    <TakeoverFrame
      center
      foot={
        <TakeoverFoot
          left={
            <Button variant="ghost" onClick={onNext}>
              Not now
            </Button>
          }
          next={onNext}
          nextLabel="Next"
        />
      }
    >
      <div className="flex flex-col items-center gap-2">
        <h1 className="m-0 font-display text-page font-normal">Connect your mail and calendar</h1>
        <p className="m-0 max-w-[58ch] text-body text-ink-2">
          Atlas reads them to find the emails and meetings that need you. Signing in goes straight
          to Google or Microsoft and back to {computer}.
        </p>
      </div>
      <ul
        aria-label="Mail and calendar"
        className="m-0 flex w-full max-w-[560px] list-none flex-col gap-2.5 p-0"
      >
        {offers.map((offer) => (
          <MailRow key={offer.provider} offer={offer} />
        ))}
      </ul>
    </TakeoverFrame>
  );
}

function MailRow({ offer }: { offer: MailOffer }) {
  const { name, brings } = WORDS[offer.provider];
  const signIn = useSignInHere(offer.provider, name);
  const mark = <ProviderMark provider={offer.provider} />;
  if (offer.connected)
    return (
      <ChoiceRow mark={mark} title={name} says={offer.account ?? brings}>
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
        <Button variant="quiet" onClick={() => void signIn.start()}>
          Reopen
        </Button>
      </ChoiceRow>
    );
  return (
    <ChoiceRow mark={mark} title={name} says={brings}>
      <Button variant="quiet" aria-label={`Connect ${name}`} onClick={() => void signIn.start()}>
        Connect
      </Button>
      {signIn.asking && (
        <NoticeDrawer c={signIn.asking} onAgree={signIn.agree} onBack={signIn.back} />
      )}
    </ChoiceRow>
  );
}
