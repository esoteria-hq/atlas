// Who a card reaches, seen before it is read: each address's face, the same face that person has on
// People. Faces only stand beside addresses, never in place of them: a yes is given to an address.
import type { ApprovalCard } from "../../../contract/generated";
import { type Person, usePeople } from "../../api/people";
import { Face } from "../../components/face";
import { cn } from "../../lib/utils";
import { type Me, shownAs, useMe, whoOf } from "../calendar";
import { initials } from "../rolodex";

/** Who a card would reach, by address: an email's people and a meeting's; none for the rest. */
export function reachedBy(card: ApprovalCard): readonly string[] {
  const { body } = card;
  if (body.kind === "email.send") return [...body.email.to, ...body.email.cc, ...body.email.bcc];
  if (body.kind === "calendar.change") return body.calendar.attendees;
  return [];
}

const MOST_FACES = 3;
export const NOBODY: readonly Person[] = [];

export function faceFor(address: string, people: readonly Person[], me: Me) {
  const [who] = whoOf([address], people, me);
  const name = who ? shownAs(who).name : address;
  return { name, letters: initials(name.replace(/[._+-]+/g, " ")) || "@" };
}

/** Three faces at most, overlapped; the rest are a count. The words beside it name everyone. */
export function FaceStack({
  addresses,
  size = "s",
  className,
}: {
  addresses: readonly string[];
  size?: "s" | "m";
  className?: string;
}) {
  const people = usePeople(addresses).data?.people ?? NOBODY;
  const me = useMe();
  if (addresses.length === 0) return null;
  const drawn = addresses.length > MOST_FACES + 1 ? addresses.slice(0, MOST_FACES) : addresses;
  const more = addresses.length - drawn.length;
  return (
    <span
      aria-hidden="true"
      data-face-stack=""
      className={cn("flex flex-none items-center", className)}
    >
      {drawn.map((address, index) => {
        const { name, letters } = faceFor(address, people, me);
        return (
          <Face
            key={`${index}:${address}`}
            name={name}
            initials={letters}
            size={size}
            ring={drawn.length > 1}
            className={index > 0 ? "-ml-1.5" : undefined}
          />
        );
      })}
      {more > 0 && <span className="pl-1.5 text-faint text-ink-3">+{more}</span>}
    </span>
  );
}
