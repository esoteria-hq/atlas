// A launch card's body: an Atlas campaign about to start sending, or an app's action starting one.
import type {
  AppLaunch,
  CampaignSend,
  EmailVariant,
  SequenceEmail,
} from "../../../contract/generated";
import { useRepZone } from "../../api/settings";
import { scheduleWords } from "../../lib/field-words";
import { CardDetails } from "../../components/card-frame";
import { CameBack, Lines, runsOnLines, QUIET } from "./card-parts";

function people(count: number): string {
  return count === 1 ? "1 person" : `${count.toLocaleString("en-US")} people`;
}

function days(count: number): string {
  return count === 1 ? "1 day" : `${count.toLocaleString("en-US")} days`;
}

/** An app's action name as words: "addLeadsToCampaign" reads "Add leads to campaign". */
export function actionWords(action: string): string {
  const words = action
    .replace(/([a-z0-9])([A-Z])/g, "$1 $2")
    .replace(/[-_]+/g, " ")
    .trim()
    .toLowerCase();
  return words.charAt(0).toUpperCase() + words.slice(1);
}

function Version({ variant, label }: { variant: EmailVariant; label: string | null }) {
  const subject = variant.subject || "In the same thread";
  return (
    <>
      <p className="font-medium">{label ? `${label}: ${subject}` : subject}</p>
      <p className="whitespace-pre-wrap">{variant.text}</p>
    </>
  );
}

function Emails({ emails }: { emails: SequenceEmail[] }) {
  return (
    <ol aria-label="Emails" className="mt-2 flex flex-col gap-2">
      {emails.map((email, n) => (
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
  const zone = useRepZone();
  const adding = campaign.action === "add_people";
  const line = [
    people(campaign.people),
    campaign.sending_accounts.length > 0 ? `from ${campaign.sending_accounts.join(", ")}` : "",
    campaign.schedule.map((line) => scheduleWords(line, zone)).join("; "),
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
          you left them out: its yes sends nothing until you remove them from the campaign in
          Instantly.
        </p>
      )}
      <CardDetails
        label={
          campaign.emails.length === 1
            ? "Read the email"
            : `Read the ${campaign.emails.length} emails`
        }
      >
        <Emails emails={campaign.emails} />
      </CardDetails>
      {done && campaign.outcome && <p className="m-0 mt-1">{campaign.outcome}</p>}
    </div>
  );
}

function capitalised(word: string): string {
  return word.charAt(0).toUpperCase() + word.slice(1);
}

/** The title the engine makes for an app's action when Atlas wrote none, which names it already. */
export const actionTitle = ({ action, app }: { action: string; app: string }): string =>
  `Run ${action} in ${app}`;

/** `done`: it went through, so what came back is the app's answer. `titled`: the card's title is
 * the action, so its line folds. */
export function AppLaunchShown({
  launch,
  done,
  titled = false,
}: {
  launch: AppLaunch;
  done: boolean;
  titled?: boolean;
}) {
  const outcome = launch.outcome;
  const runs = runsOnLines(launch.runs_on);
  return (
    <div className="flex flex-col gap-1.5">
      <Lines
        alsoFolded={[
          ["Action", titled && actionWords(launch.action)],
          [
            capitalised(launch.called),
            /^\d+$/.test(launch.campaign ?? "") ? launch.campaign : null,
          ],
          ...runs.inside,
        ]}
        lines={[
          ["Action", !titled && actionWords(launch.action)],
          // An app that names it only by its number says nothing the title doesn't.
          [
            capitalised(launch.called),
            /^\d+$/.test(launch.campaign ?? "") ? null : (launch.campaign ?? "not named"),
          ],
          [
            "People",
            launch.people === null ? `everyone in the ${launch.called}` : people(launch.people),
          ],
          ...runs.shown,
        ]}
      />
      {done && outcome && <p className="m-0 mt-1">{outcome.said}</p>}
      {done && outcome?.answer && <CameBack answer={outcome.answer} />}
    </div>
  );
}
