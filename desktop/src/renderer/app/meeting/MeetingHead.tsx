// A meeting's head: who it is with, large, beside its name, its time and what they are to the
// user. With no one else on it, its day stands in their place.
import type { ReactNode } from "react";
import { Face } from "../../components/face";
import { FaceStack, initials } from "../rolodex";

export function MeetingHead({
  date,
  day,
  when,
  visuals,
  faces,
  people,
  right,
  children,
}: {
  /** The day it is on. */
  date: Date;
  /** The day in words: "Today", "Sun Dec 27". */
  day: string;
  when: string;
  visuals: number;
  /** Everyone on it but the user, by name. */
  faces: readonly string[];
  people: ReactNode;
  right?: ReactNode;
  children: ReactNode;
}) {
  const [first] = faces;
  return (
    <div className="flex flex-wrap items-start gap-x-5 gap-y-3">
      {first !== undefined && faces.length === 1 ? (
        <Face name={first} initials={initials(first)} size="xl" />
      ) : first !== undefined ? (
        <FaceStack names={faces} size="l" className="pt-2" />
      ) : (
        <span
          aria-hidden="true"
          className="grid size-[72px] flex-none grid-rows-[22px_1fr] overflow-hidden rounded-[16px] bg-paper-2 text-center text-ink shadow-(--shadow-raise)"
        >
          <span className="bg-ink text-faint leading-[22px] font-medium text-paper-2">
            {date.toLocaleDateString("en-US", { weekday: "short" })}
          </span>
          <span className="self-center font-display text-[30px] leading-none">
            {date.getDate()}
          </span>
        </span>
      )}
      <div className="flex min-w-0 flex-[1_1_260px] flex-col gap-1">
        <h1
          tabIndex={-1}
          className="m-0 font-display text-page [overflow-wrap:anywhere] outline-none max-[760px]:text-page-narrow"
        >
          {children}
        </h1>
        <ul
          aria-label="At a glance"
          data-page-line=""
          className="m-0 flex list-none flex-wrap items-center gap-x-2 gap-y-0.5 p-0 text-meta text-ink-3"
        >
          <li>
            <b className="font-medium text-ink">{day}</b>
            <span aria-hidden="true" className="mx-2 text-ink-4">
              ·
            </span>{" "}
            <span data-content="">{when}</span>
          </li>
          {visuals > 0 && (
            <li className="flex items-center gap-2">
              <span aria-hidden="true" className="text-ink-4">
                ·
              </span>
              <b className="font-medium text-ink">Visuals · {visuals}</b>
            </li>
          )}
        </ul>
        {people}
      </div>
      {right && (
        <div className="ml-auto flex flex-wrap items-center gap-2 max-[760px]:ml-0 max-[760px]:w-full">
          {right}
        </div>
      )}
    </div>
  );
}
