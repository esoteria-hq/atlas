// Execution on this Mac (elsewhere, this computer), a setting in the Commands drawer: whether
// Atlas may run commands that change this computer, asked every time (the default), always
// allowed, or never.
// The engine keeps it per computer (`mac_execution.*`); a command's card's Always allow and Never
// change it too (docs/adr/2026-11-02-atlas-runs-commands-that-change-the-users-computer.md).
import { answerOf } from "../../api";
import { computerWord, onMac, thisMacOrComputer } from "../../lib/platform";
import { useThisDevice } from "../../lib/this-device";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import type { MacExecution, MacExecutionListResult } from "../../../contract/generated";
import { useEngine } from "../../api/engine-context";

const KEY = ["mac-execution"] as const;

const choices = (): { mode: MacExecution; label: string; said: string }[] => [
  { mode: "ask", label: "Ask every time", said: "Atlas asks before each command." },
  {
    mode: "always",
    label: "Always allow",
    said: "Atlas runs what you ask for; anything nobody asked for still gets a card.",
  },
  {
    mode: "never",
    label: "Never allow",
    // Only a Mac has the sealed box that reads; a PC or Linux runs no command at all.
    said: onMac()
      ? "Atlas only reads, in its sealed box."
      : `Atlas runs no commands on this ${computerWord()}.`,
  },
];

export function ExecutionSetting() {
  const engine = useEngine();
  const queries = useQueryClient();
  const here = useThisDevice();
  const thisOne = thisMacOrComputer();
  const listed = useQuery({
    queryKey: KEY,
    queryFn: () => engine.request("mac_execution.list", {}),
  });
  const [problem, setProblem] = useState<string | null>(null);
  const computer = listed.data?.computers.find((each) => each.device_id === here);
  if (!computer) return null;
  const choose = (mode: MacExecution) => {
    setProblem(null);
    engine
      .once("mac_execution.set", { device_id: computer.device_id, mode })
      .then(answerOf)
      .then(
        (changed) =>
          queries.setQueryData<MacExecutionListResult>(KEY, (was) =>
            was
              ? {
                  computers: was.computers.map((each) =>
                    each.device_id === changed.device_id ? changed : each,
                  ),
                }
              : was,
          ),
        () => setProblem("Atlas couldn't change that. Try again."),
      );
  };
  return (
    <fieldset className="m-0 flex flex-col gap-2 border-0 p-0">
      <legend className="mb-1 text-meta font-medium">Commands that change {thisOne}</legend>
      <div role="radiogroup" aria-label={`Execution on ${thisOne}`} className="flex flex-col gap-2">
        {choices().map(({ mode, label, said }) => (
          <label key={mode} className="flex items-start gap-2 text-meta">
            <input
              type="radio"
              name="execution"
              aria-label={label}
              aria-describedby={`execution-${mode}`}
              checked={computer.mode === mode}
              onChange={() => choose(mode)}
            />
            <span>
              {label}
              <span id={`execution-${mode}`} className="block text-ink-3">
                {said}
              </span>
            </span>
          </label>
        ))}
      </div>
      {problem && (
        <p role="alert" className="m-0 text-meta text-deny">
          {problem}
        </p>
      )}
    </fieldset>
  );
}
