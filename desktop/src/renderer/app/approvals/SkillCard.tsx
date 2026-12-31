// A "Save as a skill?" card's body: why Atlas offers it, the skill's name and use, and its recipe.
import type { SkillSuggestion } from "../../../contract/generated";
import { CardDetails } from "../../components/card-frame";
import { Lines, QUIET } from "./card-parts";

export function SkillShown({ skill, done }: { skill: SkillSuggestion; done: boolean }) {
  return (
    <div className="flex flex-col gap-2">
      <Lines
        divided={!!skill.why}
        lines={[
          ["Skill", <span className="font-medium text-ink">{skill.name}</span>],
          ["When", skill.description],
        ]}
      />
      {skill.why && (
        <p className="m-0 text-body whitespace-pre-wrap text-ink-2 [overflow-wrap:anywhere]">
          {skill.why}
        </p>
      )}
      <CardDetails label="Read the recipe">
        <pre className="m-0 mt-1 overflow-x-auto rounded-inset bg-paper p-2.5 font-mono text-faint whitespace-pre-wrap text-ink-2">
          {skill.body}
        </pre>
      </CardDetails>
      {done && (
        <p className={QUIET}>
          {skill.action === "update"
            ? "Updated. Atlas follows it from the next time this comes up."
            : "Saved. Atlas follows it from the next time this comes up."}
        </p>
      )}
    </div>
  );
}
