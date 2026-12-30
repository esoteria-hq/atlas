// The Calendar as other pages use it: a meeting's words, its people and its papers, and Join.
export { DayRibbon } from "./DayRibbon";
export { DealStakePill, EveryoneInvited, GuestLine, ManyGuests, useMe } from "./MeetingGuests";
export {
  dayName,
  dayWindow,
  daysFrom,
  endOf,
  isAllDay,
  isOn,
  isOver,
  joinable,
  meetingName,
  nextToday,
  startOf,
  timeOfDay,
  timeStamp,
  timeSpan,
  webLink,
} from "./calendar-words";
export { type DocKey, type DocRow, docsOf } from "./meeting-docs";
export { endedSaid, meetingLine, type MeetingLine } from "./meeting-line";
export {
  countOf,
  guestsOf,
  lineOf,
  ONE_BY_ONE,
  organizerOf,
  relationshipOf,
  shownAs,
  type Me,
  type Who,
  whoOf,
} from "./meeting-people";
export { dayOf, type Zone } from "../../lib/day-clock";
export { useJoin } from "./use-join";
export {
  type CardNeed,
  draftWords,
  entryThem,
  meetingsWith,
  needsAbout,
  nextOf,
  themOf,
  useMeetingsAround,
} from "./with-them";
