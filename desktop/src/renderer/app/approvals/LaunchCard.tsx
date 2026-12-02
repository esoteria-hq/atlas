// A launch card's body: an Atlas campaign in Instantly about to start sending, or people about to
// be added to one that is (who they are, and who the rep left out), with every version of each
// email in order, how many people, who each email is copied to, the sending accounts, when it
// sends and its daily limit; once done, what Instantly says now (one sending from the rep's Atlas
// mailboxes never names the supplier, nor sends the rep to it). Or, for any app, its action
// starting a campaign or sequence, or adding people to one: the app, the action, which campaign,
// how many people and what it runs on; once done, what the app answered. Neither has an editor:
// what it sends is changed by asking Atlas again.
import type {
  AppLaunch,
  CampaignSend,
  EmailVariant,
  SequenceEmail,
} from "../../../contract/generated";
import { CardDetails } from "../../components/card-frame";
import { CameBack, Lines, RunsOn, QUIET } from "./card-parts";

function people(count: number): string {
  return count === 1 ? "1 person" : `${count.toLocaleString("en-US")} people`;
}

function days(count: number): string {
  return count === 1 ? "1 day" : `${count.toLocaleString("en-US")} days`;
}

/** An app's own name for an action as words: "addLeadsToCampaign" and "Start-Sequence" read as
 * "Add leads to campaign" and "Start sequence". */
export function actionWords(action: string): string {
  const words = action
    .replace(/([a-z0-9])([A-Z])/g, "$1 $2")
    .replace(/[-_]+/g, " ")
    .trim()
    .toLowerCase();
  return words.charAt(0).toUpperCase() + words.slice(1);
}

/** One version of an email: its subject (a follow-up in the same thread has none) and its words;
 * `label` names it among several ("Version A"). */
function Version({ variant, label }: { variant: EmailVariant; label: string | null }) {
  const subject = variant.subject || "In the same thread";
  return (
    <>
      <p className="font-medium">{label ? `${label}: ${subject}` : subject}</p>
      <p className="whitespace-pre-wrap">{variant.text}</p>
    </>
  );
}

/** The sequence in order: every version of each email, and how long Instantly waits before the
 * next. */
function Emails({ emails }: { emails: SequenceEmail[] }) {
  return (
    <ol aria-label="Emails" className="mt-2 flex flex-col gap-2">
      {emails.map((email, n) => (
        // The sequence never changes order once proposed, so its place is its key.
        <li key={n} className="rounded-inset p-2.5 shadow-[inset_0_0_0_1px_var(--color-hair-2)]">
          <p className={QUIET}>Email {n + 1}</p>
          {email.variants.map((variant, v) => (
            <Version
              key={v}
              variant={variant}
              label={email.variants.length > 1 ? `Version ${String.fromCharCode(65 + v)}` : null}
            />
          ))}
          {n < emails.length - 1 && (
            <p className={QUIET}>Then waits {days(email.then_wait_days)}</p>
          )}
        </li>
      ))}
    </ol>
  );
}

/** `done`: the card went through, so Instantly's words are its outcome. */
export function LaunchShown({
  campaign,
  done,
  waiting = false,
}: {
  campaign: CampaignSend;
  done: boolean;
  waiting?: boolean;
}) {
  const adding = campaign.action === "add_people";
  // One line for who, from where and when, as Grok Bot keeps a card to its facts; the heading names
  // the campaign (the user, 2026-11-06: said once), and the emails fold under Details.
  const line = [
    people(campaign.people),
    campaign.sending_accounts.length > 0 ? `from ${campaign.sending_accounts.join(", ")}` : "",
    campaign.schedule.join("; "),
    campaign.daily_limit === null ? "" : `${campaign.daily_limit.toLocaleString("en-US")} a day`,
  ]
    .filter(Boolean)
    .join(" · ");
  return (
    <div className="flex flex-col gap-1">
      {adding && waiting && <p className={QUIET}>They get its emails as soon as you say yes.</p>}
      <p className="m-0 text-meta text-ink-2">{line}</p>
      <Lines
        lines={[
          ["Adding", adding ? campaign.adding.join(", ") : null],
          ["Left out", adding ? campaign.left_out.join(", ") : null],
          ["Copied to", campaign.cc.join(", ")],
          ["Blind copied to", campaign.bcc.join(", ")],
        ]}
      />
      {!adding && campaign.left_out.length > 0 && (
        <p className="m-0 text-meta text-warn">
          {campaign.left_out.join(", ")} {campaign.left_out.length === 1 ? "is" : "are"} in it, but
          you left them out:{" "}
          {campaign.atlas_mailboxes
            ? "its yes sends nothing while they are."
            : "its yes sends nothing until you remove them from the campaign in Instantly."}
        </p>
      )}
      <CardDetails>
        <Emails emails={campaign.emails} />
      </CardDetails>
      {done && campaign.outcome && <p className="mt-2">{campaign.outcome}</p>}
    </div>
  );
}

/** A word as the start of a line: sequence → Sequence. */
function capitalised(word: string): string {
  return word.charAt(0).toUpperCase() + word.slice(1);
}

/** An app's launch. `done`: it went through, so what came back is the app's answer; one that
 * stopped says why in the card's problem instead. That it starts at once is its risk line's to
 * say, beside its keys. */
export function AppLaunchShown({ launch, done }: { launch: AppLaunch; done: boolean }) {
  const outcome = launch.outcome;
  return (
    <div className="flex flex-col gap-1">
      <Lines
        lines={[
          ["Action", actionWords(launch.action)],
          [capitalised(launch.called), launch.campaign ?? "not named"],
          [
            "People",
            launch.people === null ? `everyone in the ${launch.called}` : people(launch.people),
          ],
        ]}
      />
      <RunsOn runsOn={launch.runs_on} />
      {done && outcome && <p className="mt-2">{outcome.said}</p>}
      {done && outcome?.answer && <CameBack answer={outcome.answer} />}
    </div>
  );
}
