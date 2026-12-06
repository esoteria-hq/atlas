// A "Save as a skill?" card's body: why Atlas offers it, the skill's name and use, and its recipe.
import type { SkillSuggestion } from "../../../contract/generated";
import { Lines, QUIET } from "./card-parts";

export function SkillShown({ skill, done }: { skill: SkillSuggestion; done: boolean }) {
  return (
    <div className="flex flex-col gap-1">
      <p className="whitespace-pre-wrap">{skill.why}</p>
      <Lines
        lines={[
          ["Skill", skill.name],
          ["When", skill.description],
        ]}
      />
      <details className="mt-1">
        <summary className={QUIET}>The recipe</summary>
        <pre className="mt-1 whitespace-pre-wrap text-xs">{skill.body}</pre>
      </details>
      <p className={QUIET}>
        {done
          ? skill.action === "update"
            ? "Updated. Atlas follows it from the next time this comes up."
            : "Saved. Atlas follows it the next time this comes up."
          : "Nothing is saved until you press it."}
      </p>
    </div>
  );
}
