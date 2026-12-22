// The optional backup editor preserves the complete saved microphone order.
import type { MicrophoneChoice } from "../../../shared/audio-preferences";
import { Button } from "../../components/ui/button";
import { Select } from "../../components/ui/select";

export function MicrophoneOrder({
  label,
  order,
  names,
  onChange,
}: {
  label: string;
  order: readonly MicrophoneChoice[];
  names: string[] | null;
  onChange(order: MicrophoneChoice[]): void;
}) {
  const move = ({ at, by }: { at: number; by: number }) => {
    const next = [...order];
    const item = next.splice(at, 1)[0];
    if (item) {
      next.splice(at + by, 0, item);
      onChange(next);
    }
  };
  return (
    <fieldset className="flex flex-col gap-2">
      <legend>
        {label === "meeting" ? "Meeting microphones" : "Dictate and Compose microphones"}
      </legend>
      <ol className="m-0 flex list-decimal flex-col gap-2 pl-5">
        {order.map((choice, at) => {
          const name = choice.kind === "system" ? "System default" : choice.name;
          return (
            <li className="space-x-2" key={`${choice.kind}:${name}`}>
              <span>
                {name}
                {choice.kind === "device" && names !== null && !names.includes(name)
                  ? " (not connected)"
                  : ""}
              </span>
              <Button
                size="sm"
                disabled={at === 0}
                aria-label={`Move ${label} ${name} up`}
                onClick={() => move({ at, by: -1 })}
              >
                Up
              </Button>
              <Button
                size="sm"
                disabled={at === order.length - 1}
                aria-label={`Move ${label} ${name} down`}
                onClick={() => move({ at, by: 1 })}
              >
                Down
              </Button>
              <Button
                size="sm"
                aria-label={`Remove ${label} ${name}`}
                onClick={() => onChange(order.filter((_item, index) => index !== at))}
              >
                Remove
              </Button>
              {choice.kind === "system" && at < order.length - 1 && (
                <span className="text-faint">
                  {" "}
                  Choices below System default are used only if it cannot open.
                </span>
              )}
            </li>
          );
        })}
      </ol>
      {order.length === 0 && <p>System default is used.</p>}
      <AddMicrophone label={label} order={order} names={names} onChange={onChange} />
    </fieldset>
  );
}

function AddMicrophone({
  label,
  order,
  names,
  onChange,
}: {
  label: string;
  order: readonly MicrophoneChoice[];
  names: string[] | null;
  onChange(order: MicrophoneChoice[]): void;
}) {
  return (
    <Select
      className="max-w-[240px]"
      size="sm"
      aria-label={`Add ${label} microphone`}
      value=""
      onChange={(event) => {
        const value = event.target.value;
        if (value)
          onChange([
            ...order,
            value === "system" ? { kind: "system" } : { kind: "device", name: value.slice(7) },
          ]);
      }}
    >
      <option value="">Add a microphone…</option>
      {!order.some((choice) => choice.kind === "system") && (
        <option value="system">System default</option>
      )}
      {(names ?? [])
        .filter((name) => !order.some((choice) => choice.kind === "device" && choice.name === name))
        .map((name) => (
          <option key={name} value={`device:${name}`}>
            {name}
          </option>
        ))}
    </Select>
  );
}
