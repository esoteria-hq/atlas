// The voices of a recording: the user's own wears their one face, and a voice no one has named,
// with one guest it could be, asks if it is them.
import type { MeetingRecord } from "../../api/meeting";
import { useMailAccount } from "../../api/mail";
import { useAccountView } from "../../api/plan";
import { useRep } from "../../api/rep"; // allow-word: rep
import { Face } from "../../components/face";
import { shownAs, type Who } from "../calendar";
import { accountInitials, initials } from "../rolodex";

export function VoiceFace({ name, className }: { name: string; className?: string | undefined }) {
  if (name === "You") return <OwnFace className={className} />;
  return <Face name={name} initials={initials(name)} size="s" className={className} />;
}

/** The user's face as the rail's foot has it. */
function OwnFace({ className }: { className?: string | undefined }) {
  const name = useRep().data?.name?.trim() ?? "";
  const mailbox = useMailAccount().data?.account;
  const signedUpAs = useAccountView().data?.email;
  return (
    <Face
      name={name || "You"}
      initials={accountInitials(name, mailbox ?? signedUpAs)}
      size="s"
      className={className}
    />
  );
}

const UNNAMED = /^Speaker \d+$/;

/** The guests no voice is named for yet, and the one unnamed voice that could be the only one of
 * them. Atlas can't tell a voice, so this is asked, never said. */
export function unnamedVoice(
  record: MeetingRecord,
  who: readonly Who[],
): { guests: string[]; sole: string | null } {
  const voices = new Set(record.turns.flatMap(({ speaker }) => (speaker ? [speaker] : [])));
  const guests = who
    .filter((w) => !w.you)
    .map((w) => shownAs(w).name)
    .filter((name) => !voices.has(name));
  const unnamed = [...voices].filter((voice) => UNNAMED.test(voice));
  return {
    guests,
    sole: guests.length === 1 && unnamed.length === 1 ? (unnamed[0] ?? null) : null,
  };
}
