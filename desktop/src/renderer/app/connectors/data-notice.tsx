// What Atlas says before a provider's own consent page opens, as Google's user data policy asks of
// an app that sends what it reads to an AI: what Atlas reads and drafts there, where it keeps it,
// which AI gets it, Esoteria's privacy policy, and the user's Agree, which alone opens the
// provider's page.
import { useQuery } from "@tanstack/react-query";
import type { ModelRecipient } from "../../../contract/generated";
import type { Connector } from "../../api/connectors";
import { useEngine } from "../../api/engine-context";
import { modelKeyQuery } from "../../api/model-key";
import { useEngineComputer } from "../../api/self-hosted";
import { Drawer } from "../../components/drawer";
import { Icon } from "../../components/icon";
import { Button } from "../../components/ui/button";
import { ESOTERIA_HOME, PRIVACY_POLICY } from "../../lib/esoteria-links";
import { ConnectorMark, type Fact, Kv } from "./connector-parts";

/** A connector's notice: whose page its Agree opens, and what Atlas reads and drafts there. */
export interface DataNotice {
  provider: string;
  reads: string;
  drafts: string;
}

const NOTICES: Partial<Record<string, DataNotice>> = {
  google: {
    provider: "Google",
    reads: "Your Gmail and Calendar, the Drive files Atlas makes, and your Docs, Sheets and Slides",
    drafts:
      "Emails and invites. It sends only what you asked for or said yes to, unless you let it send on its own.",
  },
};

export const noticeOf = (c: Pick<Connector, "id" | "connector">): DataNotice | null =>
  NOTICES[c.connector ?? c.id] ?? null;

/** Who gets what Atlas reads, as the engine's Settings › Model read names them: the one line a
 * rule about a provider would change. */
export type Recipient =
  | { known: true; recipient: ModelRecipient | null }
  | { known: false; failed: boolean; retry: () => void };

export function useRecipient(): Recipient {
  const read = useQuery(modelKeyQuery(useEngine()));
  if (read.data) return { known: true, recipient: read.data.recipient };
  return { known: false, failed: read.isError, retry: () => void read.refetch() };
}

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
  return said.recipient
    ? `${said.recipient.shown}, the AI Atlas runs on, to do the work. Change it in Settings › Model.`
    : "No AI yet. The one you choose in Settings › Model gets it, to do the work.";
}

export function NoticeWords({ notice, recipient }: { notice: DataNotice; recipient: Recipient }) {
  const computer = useEngineComputer();
  const facts: Fact[] = [
    ["eye", "Reads", notice.reads],
    ["doc", "Drafts", notice.drafts],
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
      <Button variant="ghost" size="sm" onClick={() => window.atlas.links.open(ESOTERIA_HOME)}>
        <Icon name="out" size="xs" />
        esoteria.ai
      </Button>
    </div>
  );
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
  onBack?: () => void;
}) {
  return (
    <div className="flex flex-wrap gap-2">
      <Button variant="primary" disabled={disabled || !recipient.known} onClick={onAgree}>
        <Icon name="out" size="s" />
        Agree and continue to {notice.provider}
      </Button>
      {onBack && (
        <Button variant="ghost" onClick={onBack}>
          Not now
        </Button>
      )}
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
