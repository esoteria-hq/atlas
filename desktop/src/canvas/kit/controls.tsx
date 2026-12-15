// Controls that change only what the reader sees, and the reply button, which reaches the chat.
import type { ReactNode } from "react";
import { isSharedCanvas, REPLY_MOST, tellHost } from "./host";
import { placed } from "./place";

export type ButtonVariant = "primary" | "quiet";

export function Button(props: {
  label: string;
  onClick: () => void;
  /** `primary` fills the one action a row leads with; the rest stay quiet. */
  variant?: ButtonVariant;
  disabled?: boolean;
}): ReactNode {
  return (
    <button
      className="ac-button"
      data-variant={props.variant ?? "quiet"}
      disabled={props.disabled}
      onClick={props.onClick}
      {...placed(props)}
    >
      {props.label}
    </button>
  );
}

/** Shows status Atlas recorded; the reader can't tick it. */
export function Checkbox(props: { label?: string; value: boolean; disabled?: boolean }): ReactNode {
  return (
    <span className="ac-check" {...placed(props)}>
      <span className="ac-box" data-done={props.value} role="img" aria-label={String(props.value)}>
        {props.value ? "✓" : ""}
      </span>
      {props.label}
    </span>
  );
}

export function Input(props: {
  label?: string;
  value: string;
  onChange: (value: string) => void;
  placeholder?: string;
  type?: "text" | "number";
}): ReactNode {
  return (
    <label className="ac-field" {...placed(props)}>
      {props.label && <span>{props.label}</span>}
      <input
        type={props.type ?? "text"}
        value={props.value}
        placeholder={props.placeholder}
        onChange={(event) => props.onChange(event.target.value)}
      />
    </label>
  );
}

export interface SelectOption<T extends string = string> {
  value: T;
  label: string;
}

export function Select<T extends string = string>(props: {
  label?: string;
  options: (T | SelectOption<T>)[];
  value: T;
  onChange: (value: T) => void;
  placeholder?: string;
  disabled?: boolean;
}): ReactNode {
  const options = props.options.map((option) =>
    typeof option === "string" ? { value: option, label: option } : option,
  );
  return (
    <label className="ac-field" {...placed(props)}>
      {props.label && <span>{props.label}</span>}
      <select
        value={props.value}
        disabled={props.disabled}
        onChange={(event) => {
          const chosen = options.find((option) => option.value === event.target.value);
          if (chosen) props.onChange(chosen.value);
        }}
      >
        {props.placeholder && (
          <option value="" disabled>
            {props.placeholder}
          </option>
        )}
        {options.map((option) => (
          <option key={option.value} value={option.value}>
            {option.label}
          </option>
        ))}
      </select>
    </label>
  );
}

export function Toggle(props: {
  label?: string;
  value: boolean;
  onChange: (value: boolean) => void;
  disabled?: boolean;
}): ReactNode {
  return (
    <button
      className="ac-toggle ac-collapse"
      role="switch"
      aria-checked={props.value}
      disabled={props.disabled}
      onClick={() => props.onChange(!props.value)}
      {...placed(props)}
    >
      <span className="ac-switch" data-on={props.value} />
      {props.label}
    </button>
  );
}

/** Sends `text` (up to 300 characters) into the chat as the user's next message. */
export function ReplyButton(props: {
  label: string;
  text: string;
  variant?: ButtonVariant;
}): ReactNode {
  return (
    <button
      className="ac-button"
      data-variant={props.variant ?? "quiet"}
      onClick={() => tellHost({ kind: "reply", text: props.text.slice(0, REPLY_MOST) })}
      {...placed(props)}
    >
      {props.label}
    </button>
  );
}

/** Asks the desktop host to run a linked routine; hidden on shared web views. */
export function RoutineButton(props: {
  routineId: string;
  label: string;
  variant?: ButtonVariant;
}): ReactNode {
  if (isSharedCanvas()) return null;
  return (
    <button
      className="ac-button ac-routine-btn"
      data-variant={props.variant ?? "quiet"}
      onClick={() =>
        tellHost({ kind: "run_routine", routineId: props.routineId, label: props.label })
      }
      {...placed(props)}
    >
      {props.label}
    </button>
  );
}

/** Proposes an Atlas action for the user to confirm in chat; hidden on shared web views. */
export function ActionButton(props: {
  label: string;
  action: string;
  prompt: string;
  summary?: string;
  variant?: ButtonVariant;
}): ReactNode {
  if (isSharedCanvas()) return null;
  return (
    <button
      className="ac-button ac-action-btn"
      data-variant={props.variant ?? "quiet"}
      onClick={() =>
        tellHost({
          kind: "propose_action",
          label: props.label,
          action: props.action,
          prompt: props.prompt,
          ...(props.summary !== undefined ? { summary: props.summary } : {}),
        })
      }
      {...placed(props)}
    >
      {props.label}
    </button>
  );
}
