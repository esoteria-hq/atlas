// What Atlas says before a provider's own consent page opens, as Google's user data policy asks of
// an app that sends what it reads to an AI: what Atlas reads, drafts and changes there, where it
// keeps it, every company that can get some of it, Esoteria's privacy policy and how to delete it,
// and the user's Agree, which alone opens the provider's page.
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import type { DataRecipient } from "../../../contract/generated";
import { type Connector, connectorId } from "../../api/connectors";
import { useEngine } from "../../api/engine-context";
import { modelKeyQuery } from "../../api/model-key";
import { useEngineComputer } from "../../api/self-hosted";
import { Drawer } from "../../components/drawer";
import { Icon } from "../../components/icon";
import { Button } from "../../components/ui/button";
import { DELETE_YOUR_DATA, ESOTERIA_HOME, PRIVACY_POLICY } from "../../lib/esoteria-links";
import { ConnectorMark, type Fact, Kv } from "./connector-parts";

/** A connector's notice: whose page its Agree opens, and what Atlas reads, drafts and changes
 * there. */
export interface DataNotice {
  provider: string;
  reads: string;
  drafts: string;
  changes: string;
}

const NOTICES: Partial<Record<string, DataNotice>> = {
  google: {
    provider: "Google",
    reads: "Your Gmail and Calendar, the Drive files Atlas makes, and your Docs, Sheets and Slides",
    drafts:
      "Emails and invites. It sends only what you asked for or said yes to, unless you let it send on its own.",
    // What Google's catalogue lets it call (atlas/integrations/google_catalogue.py): it refuses
    // every delete but a calendar event's cancel, and comments or shares only on files it made.
    changes:
      "When you ask, it edits your Docs, Sheets and Slides; adds, moves and cancels events and answers invites; labels and archives mail; and makes files in Drive, sharing only ones it made. It never deletes your mail or files.",
  },
};

export const noticeOf = (c: Pick<Connector, "id" | "identity">): DataNotice | null =>
  NOTICES[connectorId(c)] ?? null;

/** Every company that can get some of what Atlas reads, as Settings › Models › Language names
 * them with what each gets, plus each entry's Google data policy rule. */
export type Recipient =
  | { known: true; recipients: DataRecipient[] }
  | { known: false; failed: boolean; retry: () => void };

export function useRecipient(): Recipient {
  const read = useQuery(modelKeyQuery(useEngine()));
  if (read.data) return { known: true, recipients: read.data.recipients };
  return { known: false, failed: read.isError, retry: () => void read.refetch() };
}

const lowerFirst = (words: string) => words.charAt(0).toLowerCase() + words.slice(1);

function recipientWords(said: Recipient) {
  if (!said.known)
    return said.failed ? (
      <span className="flex flex-wrap items-center gap-2">
        Atlas couldn't read which AI it runs on.
        <Button size="sm" variant="quiet" onClick={said.retry}>
          Try again
        </Button>
      </span>
    ) : (
      "Reading which AI Atlas runs on…"
    );
  const ai = said.recipients.some((each) => each.runs_atlas);
  return (
    <span className="flex flex-col gap-1">
      {!ai && (
        <span>
          No AI yet. The one you choose in Settings › Models › Language gets it all, to do the work.
        </span>
      )}
      {said.recipients.length > 0 && (
        <ul aria-label="Who gets it" className="m-0 flex list-none flex-col gap-1 p-0">
          {said.recipients.map((each) => (
            <li key={each.name}>
              <b className="font-medium">{each.shown}</b>
              {each.runs_atlas && ", the AI Atlas runs on"}: {lowerFirst(each.gets)}.
            </li>
          ))}
        </ul>
      )}
      {ai && <span className="text-ink-3">Change the AI in Settings › Models › Language.</span>}
    </span>
  );
}

export function NoticeWords({ notice, recipient }: { notice: DataNotice; recipient: Recipient }) {
  const computer = useEngineComputer();
  const facts: Fact[] = [
    ["eye", "Reads", notice.reads],
    ["doc", "Drafts", notice.drafts],
    ["pen", "Changes", notice.changes],
    ["computer", "Keeps it", `On ${computer}`],
    ["spark", "Sent to", recipientWords(recipient)],
  ];
  return (
    <div className="flex flex-col gap-3">
      <p className="m-0 text-body">
        Before {notice.provider} asks for your OK, here's what Atlas does with your{" "}
        {notice.provider} data.
      </p>
      <Kv rows={facts} />
      <p className="m-0 text-faint text-ink-3">
        You can disconnect any time, and choose then whether Atlas deletes what it read.
      </p>
      <EsoteriaLinks />
    </div>
  );
}

export function EsoteriaLinks() {
  return (
    <div className="flex flex-wrap gap-2">
      <Button variant="ghost" size="sm" onClick={() => window.atlas.links.open(PRIVACY_POLICY)}>
        <Icon name="out" size="xs" />
        Privacy policy
      </Button>
      <Button variant="ghost" size="sm" onClick={() => window.atlas.links.open(DELETE_YOUR_DATA)}>
        <Icon name="out" size="xs" />
        Delete your data
      </Button>
      <Button variant="ghost" size="sm" onClick={() => window.atlas.links.open(ESOTERIA_HOME)}>
        <Icon name="out" size="xs" />
        esoteria.ai
      </Button>
    </div>
  );
}

function optOutWords(recipient: DataRecipient): { label: string; linkLabel: string } {
  if (recipient.name === "anthropic") {
    return {
      label:
        "I've turned off 'Help improve Claude' in Claude Privacy Settings (or use a Team or Enterprise plan) so Anthropic won't train on my Google data.",
      linkLabel: "Claude privacy settings",
    };
  }
  return {
    label:
      "I've turned off 'Improve the model for everyone' in ChatGPT Data Controls (or use a Business or Enterprise plan) so OpenAI won't train on my Google data.", // allow-word: internals
    linkLabel: "ChatGPT data controls",
  };
}

export function AgreeKeys({
  notice,
  recipient,
  disabled = false,
  onAgree,
  onBack,
}: {
  notice: DataNotice;
  recipient: Recipient;
  disabled?: boolean;
  onAgree: () => void;
  onBack?: (() => void) | undefined;
}) {
  const blocked = recipient.known
    ? recipient.recipients.filter((each) => each.google_data === "blocked")
    : [];
  const optOut =
    recipient.known && blocked.length === 0
      ? recipient.recipients.filter((each) => each.google_data === "confirm_opt_out")
      : [];
  const optOutKey = optOut.map((each) => `${each.name}:${each.opt_out_url ?? ""}`).join(",");
  const [confirmedFor, setConfirmedFor] = useState<string | null>(null);
  const needsOptOut = optOut.length > 0;
  const optOutConfirmed = !needsOptOut || confirmedFor === optOutKey;
  const blockedNames = blocked.map((each) => each.shown).join(", ");

  return (
    <div className="flex flex-col gap-3">
      {blocked.length > 0 && (
        <div
          role="alert"
          className="rounded-paper border border-warn/40 bg-warn-soft px-3 py-2.5 text-faint text-warn"
        >
          Google's user data policy doesn't allow sending Google data to {blockedNames}, whose
          standard API doesn't guarantee no model training. Switch to OpenAI, Anthropic, OpenRouter
          (no-training routing), a local model server, or a Claude or ChatGPT subscription in
          Settings › Models › Language.
        </div>
      )}
      {needsOptOut && (
        <div className="flex flex-col gap-2 rounded-paper border border-warn/40 bg-warn-soft px-3 py-2.5 text-faint text-ink-2">
          {optOut.map((each) => {
            const copy = optOutWords(each);
            const url = each.opt_out_url;
            return (
              <div key={each.name} className="flex flex-col gap-1.5">
                <label className="flex cursor-pointer items-start gap-2 leading-relaxed">
                  <input
                    type="checkbox"
                    className="mt-0.5 flex-none"
                    checked={optOutConfirmed}
                    onChange={(event) => setConfirmedFor(event.target.checked ? optOutKey : null)}
                  />
                  <span>{copy.label}</span>
                </label>
                {url && (
                  <div>
                    <Button variant="ghost" size="sm" onClick={() => window.atlas.links.open(url)}>
                      <Icon name="out" size="xs" />
                      {copy.linkLabel}
                    </Button>
                  </div>
                )}
              </div>
            );
          })}
        </div>
      )}
      <div className="flex flex-wrap gap-2">
        <Button
          variant="primary"
          disabled={disabled || !recipient.known || blocked.length > 0 || !optOutConfirmed}
          onClick={onAgree}
        >
          <Icon name="out" size="s" />
          Agree and continue to {notice.provider}
        </Button>
        {onBack && (
          <Button variant="ghost" onClick={onBack}>
            Not now
          </Button>
        )}
      </div>
    </div>
  );
}

/** The notice where a sign-in starts outside Connectors (`useSignInHere`): its Agree starts it. */
export function NoticeDrawer({
  c,
  onAgree,
  onBack,
}: {
  c: Connector;
  onAgree: () => void;
  onBack: () => void;
}) {
  const notice = noticeOf(c);
  const recipient = useRecipient();
  if (!notice) return null;
  return (
    <Drawer title={`Connect ${c.name}`} onClose={onBack}>
      <ConnectorMark c={c} large />
      <NoticeWords notice={notice} recipient={recipient} />
      <AgreeKeys notice={notice} recipient={recipient} onAgree={onAgree} onBack={onBack} />
    </Drawer>
  );
}
