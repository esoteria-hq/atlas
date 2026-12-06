// A Slack card's body: where the message goes, its files, and the words as Slack will show them.
import { useDraftFields } from "../../store/card-drafts";
import type {
  ApprovalCard,
  SlackDestination,
  SlackEdits,
  SlackMessage,
} from "../../../contract/generated";
import { KIND_FACTS } from "../../../contract/generated";
import { useConnectors } from "../../api/connectors";
import { CardFiles, type FilesOff } from "./card-files";
import { Lines, Warnings } from "./card-parts";
import { type InPlaceProps, InPlaceWords, sendsOnModEnter, useReport } from "./in-place";

function to(destination: SlackDestination): string {
  switch (destination.kind) {
    case "private_channel":
      return `${destination.label} (private channel)`;
    case "group_dm":
      return `${destination.label} (group DM)`;
    case "channel":
    case "dm":
      return destination.label;
  }
}

function Where({ card, slack, off }: { card: ApprovalCard; slack: SlackMessage; off: FilesOff }) {
  const files = slack.attached ?? [];
  const named = (card.heading ?? "").includes(slack.destination.label);
  const several = useSeveralWorkspaces(card);
  return (
    <Lines
      atFold={["To", "Replying to", "Files", ...(several ? ["Workspace"] : [])]}
      lines={[
        ["Workspace", slack.workspace],
        ["To", !named && to(slack.destination)],
        ["Replying to", slack.thread && `${slack.thread.author}: ${slack.thread.preview}`],
        [
          "Files",
          files.length > off.takenOff.length && (
            <CardFiles card={card} files={files} label="Files" off={off} />
          ),
        ],
      ]}
    />
  );
}

function useSeveralWorkspaces(card: ApprovalCard): boolean {
  const connectors = useConnectors().data?.connectors;
  const providers = KIND_FACTS[card.kind].accountProviders;
  if (!connectors || providers.length === 0) return false;
  return (
    connectors.filter(
      (connector) =>
        connector.status === "on" && providers.includes(connector.connector ?? connector.id),
    ).length > 1
  );
}

// Slack's markup for notifying everyone in a conversation, as the engine reads it.
const EVERYONE = /<!(channel|everyone|here)(?:\|[^<>]*)?>/g;

function warningsWhileEditing(slack: SlackMessage, text: string): string[] {
  const { label, members, shared } = slack.destination;
  const kept = new Set(
    [...slack.markup.matchAll(EVERYONE)]
      .map((found) => found[1])
      .filter((word) => new RegExp(`@${word}(?!\\w)`).test(text)),
  );
  const warnings = shared ? ["Shared with another company"] : [];
  if (kept.size === 0) return warnings;
  const everyone = [...kept].some((word) => word !== "here");
  const who = everyone ? "everyone" : "everyone active";
  const counted = members === null ? "" : ` (${everyone ? "" : "up to "}${members} people)`;
  return [...warnings, `Notifies ${who} in ${label}${counted}`];
}

export function SlackShown({
  card,
  slack,
  off,
}: {
  card: ApprovalCard;
  slack: SlackMessage;
  off: FilesOff;
}) {
  return (
    <div className="flex flex-col gap-1">
      <Where card={card} slack={slack} off={off} />
      <p className="mt-0.5 whitespace-pre-wrap">{slack.text}</p>
      <Warnings warnings={slack.warnings} />
    </div>
  );
}

/** Words editable while it waits (mentions as @Name); Send sends them only when changed. */
export function SlackInPlace({
  card,
  slack,
  off,
  report,
  onSend,
  marked,
}: InPlaceProps & { card: ApprovalCard; slack: SlackMessage; off: FilesOff }) {
  const [text, setText] = useDraftFields(slack.text);
  const edits: SlackEdits = text === slack.text ? {} : { text };
  useReport({ edits, ready: true }, report);
  return (
    <div className="flex flex-col gap-2" onKeyDown={sendsOnModEnter(onSend)}>
      <Where card={card} slack={slack} off={off} />
      <InPlaceWords
        label="Message"
        rows={2}
        value={text}
        changed={marked.includes("Message")}
        onChange={setText}
      />
      <Warnings
        warnings={text === slack.text ? slack.warnings : warningsWhileEditing(slack, text)}
      />
    </div>
  );
}
