// Populated Model, Effort, and Fusion Reviewer picker for Atlas Code sessions:
// 1-click mid-task switching across subscriptions, saved keys, and API keys.
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import type {
  CodeAdvisorEffort,
  CodeEffort,
  CodeModelChoice,
  CodeModelFamily,
  CodeSessionView,
} from "../../../contract/generated";
import { useCodeModels } from "../../api/code-sessions";
import { useEngine } from "../../api/engine-context";
import { modelKeyQuery } from "../../api/model-key";
import { Icon } from "../../components/icon";
import {
  DropdownMenuItem,
  DropdownMenuRadioGroup,
  DropdownMenuRadioItem,
  DropdownMenuSeparator,
} from "../../components/ui/dropdown-menu";
import { Check, type CodeSessionPatch, MenuField, MenuShell } from "./CodeBranchMenu";

const EFFORTS: readonly { effort: CodeEffort; label: string }[] = [
  { effort: "low", label: "Low" },
  { effort: "medium", label: "Medium" },
  { effort: "high", label: "High" },
];

const ADVISOR_EFFORTS: readonly { effort: CodeAdvisorEffort; label: string }[] = [
  { effort: "max", label: "Max (Default)" },
  { effort: "high", label: "High" },
  { effort: "medium", label: "Medium" },
];

const AUTO_ADVISOR_VALUE = "auto";
const DEFAULT_VALUE = "__default__";

function familyOfModel(modelId: string | null): CodeModelFamily | null {
  const name = modelId?.trim().toLowerCase() ?? "";
  if (!name) return null;
  if (name.includes("claude") || name.startsWith("anthropic/")) return "claude";
  if (
    name.startsWith("gpt-") ||
    name.startsWith("o1") ||
    name.startsWith("o3") ||
    name.startsWith("o4")
  ) {
    return "openai";
  }
  if (name.includes("gemini")) return "gemini";
  if (name.includes("deepseek")) return "deepseek";
  if (name.includes("kimi") || name.includes("moonshot")) return "kimi";
  return "other";
}

function familyOfHarness(harness: string | null | undefined): CodeModelFamily | null {
  if (harness === "claude_code") return "claude";
  if (harness === "codex") return "openai";
  if (harness === "antigravity") return "gemini";
  return null;
}

function sortReviewerChoices(
  models: readonly CodeModelChoice[],
  writerFamily: CodeModelFamily | null,
): readonly CodeModelChoice[] {
  if (!writerFamily || writerFamily === "other") return models;
  const cross: CodeModelChoice[] = [];
  const same: CodeModelChoice[] = [];
  for (const item of models) {
    if (item.family !== "other" && item.family !== writerFamily) cross.push(item);
    else same.push(item);
  }
  return [...cross, ...same];
}

function ReviewerSection({
  advisor,
  advisorEffort,
  suggestedAdvisor,
  reviewerModels,
  writerFamily,
  reviewerNote,
  onUpdate,
  close,
}: {
  advisor: string | null;
  advisorEffort: CodeAdvisorEffort;
  suggestedAdvisor: string | null;
  reviewerModels: readonly CodeModelChoice[];
  writerFamily: CodeModelFamily | null;
  reviewerNote?: string | undefined;
  onUpdate: (patch: CodeSessionPatch) => void;
  close: () => void;
}) {
  const customAdvisor =
    advisor &&
    advisor !== AUTO_ADVISOR_VALUE &&
    !reviewerModels.some((item) => item.id.toLowerCase() === advisor.toLowerCase())
      ? advisor
      : null;

  return (
    <>
      <DropdownMenuSeparator />
      <DropdownMenuItem variant="quiet" disabled>
        <span>Reviewer</span>
        {reviewerNote && (
          <span className="ml-auto shrink-0 text-faint text-ink-3">{reviewerNote}</span>
        )}
      </DropdownMenuItem>
      <DropdownMenuItem
        onSelect={() => {
          onUpdate({ advisor_model: AUTO_ADVISOR_VALUE });
          close();
        }}
      >
        <Check on={advisor === AUTO_ADVISOR_VALUE} />
        <span className="truncate">
          Auto (Fusion){suggestedAdvisor ? ` · ${suggestedAdvisor}` : ""}
        </span>
      </DropdownMenuItem>
      <DropdownMenuItem
        onSelect={() => {
          onUpdate({ clear_advisor_model: true });
          close();
        }}
      >
        <Check on={advisor === null} />
        Off
      </DropdownMenuItem>
      {reviewerModels.map((item) => {
        const selected = advisor?.toLowerCase() === item.id.toLowerCase();
        const isCrossFamily =
          writerFamily !== null &&
          writerFamily !== "other" &&
          item.family !== "other" &&
          item.family !== writerFamily;
        return (
          <DropdownMenuItem
            key={`rev-${item.id}`}
            onSelect={() => {
              onUpdate({ advisor_model: item.id });
              close();
            }}
          >
            <Check on={selected} />
            <span className="min-w-0 flex-1 truncate">{item.label}</span>
            <span className="shrink-0 text-faint text-ink-3">
              {isCrossFamily ? `Fusion · ${item.source_label}` : item.source_label}
            </span>
          </DropdownMenuItem>
        );
      })}
      {customAdvisor && (
        <DropdownMenuItem variant="quiet" disabled>
          <Check on />
          <span className="truncate">{customAdvisor}</span>
        </DropdownMenuItem>
      )}
      <MenuField
        label="Reviewer model"
        placeholder="Another reviewer model"
        action="Use"
        onTake={(model) => {
          onUpdate({ advisor_model: model });
          close();
        }}
      />
      {advisor !== null && (
        <>
          <DropdownMenuSeparator />
          <DropdownMenuItem variant="quiet" disabled>
            Reviewer effort
          </DropdownMenuItem>
          <DropdownMenuRadioGroup
            aria-label="Reviewer effort"
            value={advisorEffort}
            onValueChange={(value) => {
              const picked = ADVISOR_EFFORTS.find((item) => item.effort === value);
              if (picked) {
                if (picked.effort === "max") onUpdate({ clear_advisor_effort: true });
                else onUpdate({ advisor_effort: picked.effort });
              }
              close();
            }}
          >
            {ADVISOR_EFFORTS.map((item) => (
              <DropdownMenuRadioItem key={item.effort} value={item.effort}>
                {item.label}
              </DropdownMenuRadioItem>
            ))}
          </DropdownMenuRadioGroup>
        </>
      )}
    </>
  );
}

/** Combined model, effort, and optional reviewer picker aligned on the right of the composer. */
export function ModelEffortPicker({
  codeSession,
  showReviewer,
  reviewerNote,
  onUpdate,
}: {
  codeSession: CodeSessionView;
  showReviewer: boolean;
  reviewerNote?: string | undefined;
  onUpdate: (patch: CodeSessionPatch) => void;
}) {
  const [open, setOpen] = useState(false);
  const key = useQuery(modelKeyQuery(useEngine())).data;
  const catalog = useCodeModels(codeSession.session_id, open).data;

  const models = catalog?.models ?? [];
  const defaultLabel = catalog?.default_label || key?.model || "Profile default";
  const defaultSource = catalog?.default_source_label || "";
  const override = codeSession.model_override || null;
  const effort = codeSession.effort_override ?? null;
  const advisor = codeSession.advisor_model || null;
  const advisorEffort = codeSession.advisor_effort ?? "max";
  const suggestedAdvisor =
    codeSession.suggested_advisor_model || catalog?.suggested_advisor_model || key?.model || null;
  const effortLabel = EFFORTS.find((item) => item.effort === effort)?.label ?? null;

  const activeOverrideChoice = override
    ? models.find((item) => item.id.toLowerCase() === override.toLowerCase())
    : null;
  const modelLabel = activeOverrideChoice?.label ?? override ?? "Default";
  const triggerText = effortLabel ? `${modelLabel} · ${effortLabel}` : modelLabel;

  const activeWriterId = override ?? catalog?.default_model ?? key?.model ?? null;
  const writerFamily =
    (override ? familyOfModel(override) : familyOfHarness(codeSession.harness)) ??
    familyOfModel(activeWriterId);
  const reviewerModels = sortReviewerChoices(models, writerFamily);
  const hasCustomOverride = override !== null && activeOverrideChoice === undefined;

  return (
    <MenuShell
      label="Model and effort"
      align="end"
      onOpenChange={setOpen}
      trigger={
        <>
          <span className="truncate">{triggerText}</span>
          <Icon name="down" size="xs" />
        </>
      }
      className="max-w-[240px]"
    >
      {(close) => (
        <>
          <DropdownMenuItem variant="quiet" disabled>
            Model
          </DropdownMenuItem>
          <DropdownMenuRadioGroup
            aria-label="Model"
            value={override ?? DEFAULT_VALUE}
            onValueChange={(value) => {
              if (value === DEFAULT_VALUE) onUpdate({ clear_model_override: true });
              else onUpdate({ model_override: value });
              close();
            }}
          >
            <DropdownMenuRadioItem value={DEFAULT_VALUE}>
              <span className="min-w-0 flex-1 truncate">Default: {defaultLabel}</span>
              {defaultSource && (
                <span className="shrink-0 text-faint text-ink-3">{defaultSource}</span>
              )}
            </DropdownMenuRadioItem>
            {models.map((item) => (
              <DropdownMenuRadioItem key={item.id} value={item.id}>
                <span className="min-w-0 flex-1 truncate">{item.label}</span>
                <span className="shrink-0 text-faint text-ink-3">{item.source_label}</span>
              </DropdownMenuRadioItem>
            ))}
            {hasCustomOverride && (
              <DropdownMenuRadioItem value={override}>
                <span className="truncate">{override}</span>
              </DropdownMenuRadioItem>
            )}
          </DropdownMenuRadioGroup>
          <MenuField
            label="Model name"
            placeholder="Use another model"
            action="Use"
            onTake={(model) => {
              onUpdate({ model_override: model });
              close();
            }}
          />
          <DropdownMenuSeparator />
          <DropdownMenuItem variant="quiet" disabled>
            Effort
          </DropdownMenuItem>
          <DropdownMenuRadioGroup
            aria-label="Effort"
            value={effort ?? DEFAULT_VALUE}
            onValueChange={(value) => {
              if (value === DEFAULT_VALUE) {
                onUpdate({ clear_effort_override: true });
              } else {
                const picked = EFFORTS.find((item) => item.effort === value);
                if (picked) onUpdate({ effort_override: picked.effort });
              }
              close();
            }}
          >
            <DropdownMenuRadioItem value={DEFAULT_VALUE}>Default</DropdownMenuRadioItem>
            {EFFORTS.map((item) => (
              <DropdownMenuRadioItem key={item.effort} value={item.effort}>
                {item.label}
              </DropdownMenuRadioItem>
            ))}
          </DropdownMenuRadioGroup>
          {showReviewer && (
            <ReviewerSection
              advisor={advisor}
              advisorEffort={advisorEffort}
              suggestedAdvisor={suggestedAdvisor}
              reviewerModels={reviewerModels}
              writerFamily={writerFamily}
              reviewerNote={reviewerNote}
              onUpdate={onUpdate}
              close={close}
            />
          )}
        </>
      )}
    </MenuShell>
  );
}
