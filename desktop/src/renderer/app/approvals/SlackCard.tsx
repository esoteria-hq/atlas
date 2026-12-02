// A Slack card's body: the workspace, where the message goes (and the message a reply answers),
// the files it shares (chips that open beside the chat and come off with ✕, as an email card's),
// the words as Slack will show them, what to know before approving, and while it waits the words
// editable in place with what to know about them as edited; where it goes, and a file to add,
// are changed by asking Atlas again.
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

/** "#acme-deal", "#deal-room (private channel)", "DM with Priya Rao", "Priya Rao (group DM)". */
function to(destination: SlackDestination): string {
  switch (destination.kind) {
    case "private_channel":
      return `${destination.label} (private channel)`;
    case "group_dm":
      return `${destination.label} (group DM)`;
    // The engine's label already says which: "#acme-deal", "DM with Priya Rao".
    case "channel":
    case "dm":
      return destination.label;
  }
}

/** Where it goes, each said once (the user, 2026-11-06): the workspace by its name, and who it goes
 * to only when the heading doesn't already name them ("Post in #deals"). */
function Where({ card, slack, off }: { card: ApprovalCard; slack: SlackMessage; off: FilesOff }) {
  const files = slack.attached ?? [];
  const named = (card.heading ?? "").includes(slack.destination.label);
  const several = useSeveralWorkspaces(card);
  return (
    <Lines
      // Where it lands stays in sight: who it reaches, the message it answers, its files, and the
      // workspace once the user has more than one Slack on (R38). The message never folds.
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

/** Whether more than one connection of the card's kind is on (two Slack workspaces), counted as
 * `lost-app.ts` finds a card's connection; false until the connectors have loaded. */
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

/**
 * The engine's warnings (`slack_sends.warnings`) for the words as the rep is editing them: an
 * @channel, @everyone or @here the message had notifies while its words are kept, since the
 * engine keeps it as markup; one the rep types is plain text and notifies nobody.
 */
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

/** The message as it would go: its files those `off` hasn't taken off. */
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

/**
 * The message as it would go, its words editable in place while it waits (mentions as @Name),
 * with what to know before saying yes (the engine's, or as edited, the warnings for the words as
 * they stand); where it goes stays as it is. Send sends the words
 * only when changed. Its files come off with ✕ here too.
 */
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
