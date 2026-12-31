// The seat for Atlas's orb: in a box, up in the sky, or where the user set them down. Whichever the
// user is at, the shell's one orb comes to it (orb-air.ts), gliding from where it was.
import { createContext, use, useLayoutEffect, useRef } from "react";
import { cn } from "../../lib/utils";
import { type SeatKind, takeSeat } from "../../store/orb-seat";

/** False in a box being put away, which lets the orb go at once. */
export const BoxStands = createContext(true);

/** Where the orb sits in a box: 40 px, the height of the box's keys. */
export function OrbSeat({
  kind = "box",
  className,
}: {
  kind?: SeatKind;
  className?: string | undefined;
}) {
  const seat = useRef<HTMLSpanElement>(null);
  const stands = use(BoxStands);
  useLayoutEffect(
    () => (seat.current && stands ? takeSeat(seat.current) : undefined),
    [kind, stands],
  );
  return (
    <span
      ref={seat}
      data-orb-seat={kind}
      className={cn("orb-seat relative z-2 grid size-10 flex-none place-items-center", className)}
    />
  );
}
