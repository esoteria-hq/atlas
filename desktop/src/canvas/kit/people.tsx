// People: an avatar of initials, and a stack of them.
import type { ReactNode } from "react";
import { placed } from "./place";
import { seriesColour, useCanvasTheme } from "./theme";

export type AvatarSize = 24 | 28 | 32;

export interface AvatarPerson {
  name: string;
}

const initials = (name: string): string =>
  name
    .split(/\s+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((word) => word[0]?.toUpperCase() ?? "")
    .join("");

/** The same name always gets the same hue. */
const hueOf = (name: string): number =>
  [...name].reduce((sum, letter) => sum + letter.charCodeAt(0), 0) % 3;

function Face(props: { name: string; size: AvatarSize; neutral?: boolean }): ReactNode {
  const theme = useCanvasTheme();
  return (
    <span
      className="ac-avatar"
      data-neutral={props.neutral === true}
      title={props.name}
      style={{
        width: props.size,
        height: props.size,
        fontSize: props.size * 0.4,
        background: seriesColour(theme, hueOf(props.name)),
      }}
    >
      {initials(props.name)}
    </span>
  );
}

export function Avatar(props: { name: string; size?: AvatarSize; neutral?: boolean }): ReactNode {
  return (
    <span {...placed(props)}>
      <Face name={props.name} size={props.size ?? 28} neutral={props.neutral} />
    </span>
  );
}

export function AvatarStack(props: {
  people: AvatarPerson[];
  max?: number;
  size?: AvatarSize;
  label?: string;
}): ReactNode {
  const most = props.max ?? 4;
  const shown = props.people.slice(0, most);
  const more = props.people.length - shown.length;
  const size = props.size ?? 28;
  return (
    <span
      className="ac-stack"
      aria-label={props.people.map((person) => person.name).join(", ")}
      {...placed(props)}
    >
      {shown.map((person) => (
        <Face key={person.name} name={person.name} size={size} />
      ))}
      {more > 0 && <Face name={`+${more}`} size={size} neutral />}
      {props.label && <span className="ac-stack-label">{props.label}</span>}
    </span>
  );
}
