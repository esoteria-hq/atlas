// Settings' Invite: the user's own invite link as a QR code someone scans with their phone in
// person and as a link to copy, how many of its places are left, and who has joined through it,
// each with whether their free week has started
// (docs/adr/2026-11-25-an-invite-link-gives-a-free-week-that-starts-in-the-app.md). On your phone
// shows a second code, the invite's phone page, for the user's own phone to open and save to its
// home screen, so they can show their invite away from the computer; Email it to me sends that
// page instead. With every place taken it says so in place of the codes, as the phone page does.
// The codes are drawn here (uqr), never by an outside service. Where no gateway answers, or the
// server has no invites, it says so and draws nothing; a read that fails offers Try again.
import { useState } from "react";
import { encode } from "uqr";
import type { InvitedGuest, InviteView } from "../../../contract/generated";
import { COULDNT_EMAIL_INVITE } from "../../../shared/gateway-answer";
import { useInvite } from "../../api/invite";
import { dayOf } from "../../api/plan";
import { OutOfDateNote, useOutOfDate } from "../../components/out-of-date";
import { ReadFailed, Skeleton } from "../../components/page";
import { toast } from "../../components/toast";
import { Button } from "../../components/ui/button";
import { SettingsFrame } from "./SettingsPage";
import { CARD, Group, NOTE, Row, ROWS, VALUE } from "./settings-parts";

export function InviteTab() {
  const invite = useInvite();
  const outOfDate = useOutOfDate([invite]);
  return (
    <SettingsFrame tab="invite">
      {outOfDate && <OutOfDateNote />}
      {invite.data !== undefined ? (
        <Invite invite={invite.data} />
      ) : invite.isError ? (
        <ReadFailed what="your invite link" onRetry={() => void invite.refetch()} />
      ) : (
        <Skeleton />
      )}
    </SettingsFrame>
  );
}

function Invite({ invite }: { invite: InviteView | null }) {
  if (!invite)
    return (
      <Group title="Your invite link" anchor="invite-link">
        <p className={NOTE}>Invites aren't open on this server.</p>
      </Group>
    );
  const full = invite.places_left <= 0;
  return (
    <>
      <Group
        title="Your invite link"
        sub={full ? undefined : placesLeft(invite.places_left)}
        anchor="invite-link"
      >
        {full ? (
          <p className={NOTE}>
            Every place on your invite is taken: everyone it had room for has joined.
          </p>
        ) : (
          <LinkBox link={invite.link} />
        )}
      </Group>
      {!full && <OnYourPhone phonePage={invite.phone_page} />}
      <WhoJoined guests={invite.guests} />
    </>
  );
}

function LinkBox({ link }: { link: string }) {
  return (
    <div className={`${CARD} flex flex-wrap items-center gap-6 p-5`}>
      <QrCode text={link} label="QR code of your invite link" />
      <div className="flex min-w-[220px] flex-1 flex-col gap-3">
        <span className="flex flex-col gap-0.5">
          <b className="text-body font-medium text-ink">Scan to get Atlas free for a week</b>
          <span className="text-faint text-ink-3">
            Or send the link. Each person's week starts when they first open Atlas.
          </span>
        </span>
        <p className="m-0 select-all break-all rounded-inset bg-paper-3 px-3 py-2 font-mono text-meta text-ink">
          {link}
        </p>
        <span>
          <Button size="sm" variant="primary" onClick={() => void copyLink(link)}>
            Copy link
          </Button>
        </span>
      </div>
    </div>
  );
}

/** The user's invite on their own phone: hidden until asked for, then the phone page's code to
 * scan from this screen, said plainly not to be the invite itself, or the page by email. */
function OnYourPhone({ phonePage }: { phonePage: string }) {
  const [shown, setShown] = useState(false);
  const [asking, setAsking] = useState(false);
  const emailIt = async () => {
    setAsking(true);
    const refused = await window.atlas.account.emailInvite().catch(() => COULDNT_EMAIL_INVITE);
    setAsking(false);
    // The gateway only took the ask; the server's next minute's sweep sends it.
    toast(refused ?? "Atlas emails it to you within a minute. Open it on your phone.");
  };
  return (
    <Group title="On your phone" anchor="on-your-phone">
      {shown ? (
        <div className={`${CARD} flex flex-wrap items-center gap-6 p-5`}>
          <QrCode
            text={phonePage}
            label="QR code to open your invite on your phone"
            className="size-[136px]"
          />
          <div className="flex min-w-[220px] flex-1 flex-col gap-3">
            <span className="flex flex-col gap-0.5">
              <b className="text-body font-medium text-ink">
                Scan this with your phone's camera, then Add to Home Screen.
              </b>
              <span className="text-faint text-ink-3">
                It opens your invite on your phone, ready to show. It isn't for your guests: they
                scan the code your phone shows.
              </span>
            </span>
            <span className="flex flex-wrap items-center gap-3">
              <Button size="sm" disabled={asking} onClick={() => void emailIt()}>
                Email it to me
              </Button>
              <span className="text-faint text-ink-3">If you can't scan it from here.</span>
            </span>
          </div>
        </div>
      ) : (
        <ul className={ROWS}>
          <Row
            title="Show your invite from your phone"
            sub="Out without your computer? Keep your invite's code on your phone."
          >
            <Button size="sm" onClick={() => setShown(true)}>
              Put it on my phone
            </Button>
          </Row>
        </ul>
      )}
    </Group>
  );
}

/** A link as a QR code: dark modules on white with a four-module margin, as a phone's camera
 * reads it whatever the window's look. */
function QrCode({
  text,
  label,
  className = "size-[184px]",
}: {
  text: string;
  label: string;
  className?: string;
}) {
  const code = encode(text, { ecc: "M", border: 4 });
  const dark = code.data.flatMap((row, y) =>
    row.flatMap((on, x) => (on ? [`M${x} ${y}h1v1h-1z`] : [])),
  );
  return (
    <svg
      role="img"
      aria-label={label}
      viewBox={`0 0 ${code.size} ${code.size}`}
      shapeRendering="crispEdges"
      className={`${className} flex-none rounded-inset`}
    >
      <rect width={code.size} height={code.size} fill="#ffffff" />
      <path d={dark.join("")} fill="#000000" />
    </svg>
  );
}

function WhoJoined({ guests }: { guests: readonly InvitedGuest[] }) {
  return (
    <Group title="Who joined" anchor="who-joined">
      {guests.length === 0 ? (
        <p className={NOTE}>Nobody has joined yet.</p>
      ) : (
        <ul aria-label="Who joined" className={ROWS}>
          {guests.map((guest) => (
            <Row
              key={`${guest.email ?? ""}-${guest.joined_at}`}
              title={guest.name ?? guest.email ?? "Someone"}
              sub={[guest.name ? guest.email : null, `Joined ${dayOf(guest.joined_at)}`]
                .filter(Boolean)
                .join(" · ")}
            >
              <span className={VALUE}>
                {guest.started_at === null
                  ? "Week not started"
                  : `Free week started ${dayOf(guest.started_at)}`}
              </span>
            </Row>
          ))}
        </ul>
      )}
    </Group>
  );
}

function placesLeft(left: number): string {
  return left === 1 ? "1 place left" : `${left} places left`;
}

/** Puts the link on the clipboard and says whether it went. */
async function copyLink(link: string): Promise<void> {
  const copied = (await window.atlas.clipboard?.writeText(link).catch(() => false)) ?? false;
  toast(copied ? "Invite link copied." : "Atlas couldn't copy the link. Select it to copy it.");
}
