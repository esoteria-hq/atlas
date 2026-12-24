// Populated Model, Effort, and Fusion Reviewer picker for Atlas Code sessions:
// 1-click mid-task switching across subscriptions, saved keys, and API keys.
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import type {
  CodeAdvisorEffort,
  CodeEffort,
  CodeModelChoice,
  CodeModelFamily,
  CodeModelSource,
  CodeSessionView,
  CodeSubscriptionCapability,
  CodeSubscriptionPlan,
} from "../../../contract/generated";
import { clockAt } from "../../../shared/clock-words";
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

const PLAN_LABELS: Record<CodeSubscriptionPlan, string> = {
  claude: "Claude plan",
  chatgpt: "ChatGPT plan",
  gemini: "Gemini plan",
};

const SOURCE_TO_PLAN: Partial<Record<CodeModelSource, CodeSubscriptionPlan>> = {
  subscription_claude: "claude",
  subscription_chatgpt: "chatgpt",
  subscription_gemini: "gemini",
};

const FAMILY_TO_PLAN: Partial<Record<CodeModelFamily, CodeSubscriptionPlan>> = {
  claude: "claude",
  openai: "chatgpt",
  gemini: "gemini",
};

const FRIENDLY_MODEL_LABELS: Record<string, string> = {
  "claude-opus-5-5": "Claude Opus 5.5",
  "claude-sonnet-5-5": "Claude Sonnet 5.5",
  "claude-haiku-5-5": "Claude Haiku 5.5",
  "anthropic/claude-opus-5.5": "Claude Opus 5.5",
  "anthropic/claude-sonnet-5.5": "Claude Sonnet 5.5",
  "gpt-6-luna": "GPT-6 Luna",
  "gpt-5.6-luna": "GPT-5.6 Luna",
  "gpt-5.4": "GPT-5.4",
  "gemini-4-hydrogen": "Gemini 4 Hydrogen",
  "gemini-3.8-flash": "Gemini 3.8 Flash",
  "gemini-3.5-flash-lite": "Gemini 3.5 Flash Lite",
  "gemini-3.1-pro": "Gemini 3.1 Pro",
  "kimi-k3.1-pro": "Kimi K3.1 Pro",
  "kimi-k3.1-pro-highspeed": "Kimi K3.1 Pro Fast",
  "kimi-k3": "Kimi K3",
};

type SubscriptionMap = ReadonlyMap<CodeSubscriptionPlan, CodeSubscriptionCapability>;

const OPENAI_PREFIXES = ["gpt-", "o1", "o3", "o4", "codex"];

function familyOfModel(modelId: string | null): CodeModelFamily | null {
  const name = modelId?.trim().toLowerCase() ?? "";
  if (!name) return null;
  if (name.includes("claude") || name.startsWith("anthropic/")) return "claude";
  if (OPENAI_PREFIXES.some((prefix) => name.startsWith(prefix))) return "openai";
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

function friendlyModelLabel(modelId: string): string {
  const cleaned = modelId.trim();
  return FRIENDLY_MODEL_LABELS[cleaned.toLowerCase()] ?? cleaned;
}

function subscriptionStatusText(cap: CodeSubscriptionCapability): string | null {
  if (cap.cooling_down && cap.active_fallback) {
    return `Cooling down · using ${PLAN_LABELS[cap.active_fallback]}`;
  }
  if (cap.cooling_down && cap.resets_at) {
    return `Cooling down · resets ${clockAt(cap.resets_at * 1000)}`;
  }
  if (cap.cooling_down) return "Cooling down";
  if (cap.active_fallback) return `Using ${PLAN_LABELS[cap.active_fallback]}`;
  return null;
}

function planTag(plan: CodeSubscriptionPlan, subsByName: SubscriptionMap): string {
  const base = PLAN_LABELS[plan];
  return subsByName.get(plan)?.cooling_down ? `${base} · cooling down` : base;
}

function modelSourceTag(item: CodeModelChoice, subsByName: SubscriptionMap): string {
  const plan = SOURCE_TO_PLAN[item.source];
  if (!plan) return item.source_label;
  return planTag(plan, subsByName);
}

interface SuggestedAdvisorView {
  label: string;
  sourceLabel: string | null;
}

function resolveSuggestedAdvisor(
  suggestedId: string | null,
  models: readonly CodeModelChoice[],
  subsByName: SubscriptionMap,
): SuggestedAdvisorView | null {
  const cleaned = suggestedId?.trim();
  if (!cleaned) return null;
  const match = models.find((item) => item.id.toLowerCase() === cleaned.toLowerCase());
  if (match) {
    return { label: match.label, sourceLabel: modelSourceTag(match, subsByName) };
  }
  const fam = familyOfModel(cleaned);
  const plan = fam ? FAMILY_TO_PLAN[fam] : undefined;
  const sourceLabel = plan && subsByName.has(plan) ? planTag(plan, subsByName) : null;
  return { label: friendlyModelLabel(cleaned), sourceLabel };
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

function SubscriptionStatusNotices({
  subscriptions,
}: {
  subscriptions: readonly CodeSubscriptionCapability[];
}) {
  const notices = subscriptions.flatMap((cap) => {
    const status = subscriptionStatusText(cap);
    return status ? [{ name: cap.name, label: PLAN_LABELS[cap.name], status }] : [];
  });
  if (notices.length === 0) return null;
  return (
    <div className="my-0.5 flex flex-col gap-0.5 px-2.5 py-1" data-subscription-status="">
      {notices.map((notice) => (
        <div
          key={notice.name}
          className="flex min-w-0 items-center justify-between gap-2 text-faint text-ink-3"
        >
          <span className="shrink-0">{notice.label}</span>
          <span className="min-w-0 truncate">{notice.status}</span>
        </div>
      ))}
    </div>
  );
}

function ModelRadioSection({
  models,
  subsByName,
  override,
  defaultLabel,
  defaultSource,
  hasCustomOverride,
  onUpdate,
  close,
}: {
  models: readonly CodeModelChoice[];
  subsByName: SubscriptionMap;
  override: string | null;
  defaultLabel: string;
  defaultSource: string;
  hasCustomOverride: boolean;
  onUpdate: (patch: CodeSessionPatch) => void;
  close: () => void;
}) {
  const subscriptionModels = models.filter((item) => SOURCE_TO_PLAN[item.source] !== undefined);
  const otherModels = models.filter((item) => SOURCE_TO_PLAN[item.source] === undefined);

  return (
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
        {defaultSource && <span className="shrink-0 text-faint text-ink-3">{defaultSource}</span>}
      </DropdownMenuRadioItem>
      {subscriptionModels.length > 0 && (
        <>
          <div className="flex h-7 items-center px-2.5 text-faint text-ink-3 select-none">
            Subscriptions · {subscriptionModels.length}
          </div>
          {subscriptionModels.map((item) => (
            <DropdownMenuRadioItem key={item.id} value={item.id}>
              <span className="min-w-0 flex-1 truncate">{item.label}</span>
              <span className="shrink-0 text-faint text-ink-3">
                {modelSourceTag(item, subsByName)}
              </span>
            </DropdownMenuRadioItem>
          ))}
        </>
      )}
      {otherModels.length > 0 && (
        <>
          {subscriptionModels.length > 0 && (
            <div className="flex h-7 items-center px-2.5 text-faint text-ink-3 select-none">
              Other models · {otherModels.length}
            </div>
          )}
          {otherModels.map((item) => (
            <DropdownMenuRadioItem key={item.id} value={item.id}>
              <span className="min-w-0 flex-1 truncate">{item.label}</span>
              <span className="shrink-0 text-faint text-ink-3">{item.source_label}</span>
            </DropdownMenuRadioItem>
          ))}
        </>
      )}
      {hasCustomOverride && override && (
        <DropdownMenuRadioItem value={override}>
          <span className="truncate">{override}</span>
        </DropdownMenuRadioItem>
      )}
    </DropdownMenuRadioGroup>
  );
}

function ReviewerSection({
  advisor,
  advisorEffort,
  suggestedAdvisor,
  reviewerModels,
  subsByName,
  writerFamily,
  reviewerNote,
  onUpdate,
  close,
}: {
  advisor: string | null;
  advisorEffort: CodeAdvisorEffort;
  suggestedAdvisor: SuggestedAdvisorView | null;
  reviewerModels: readonly CodeModelChoice[];
  subsByName: SubscriptionMap;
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
        <span className="min-w-0 flex-1 truncate">
          Auto (Fusion){suggestedAdvisor ? ` · ${suggestedAdvisor.label}` : ""}
        </span>
        {suggestedAdvisor?.sourceLabel && (
          <span className="shrink-0 text-faint text-ink-3">{suggestedAdvisor.sourceLabel}</span>
        )}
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
        const sourceTag = modelSourceTag(item, subsByName);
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
              {isCrossFamily ? `Fusion · ${sourceTag}` : sourceTag}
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
  const subscriptions = catalog?.subscriptions ?? [];
  const subsByName: SubscriptionMap = new Map(subscriptions.map((cap) => [cap.name, cap]));
  const defaultLabel = catalog?.default_label || key?.model || "Profile default";
  const defaultSource = catalog?.default_source_label || "";
  const override = codeSession.model_override || null;
  const effort = codeSession.effort_override ?? null;
  const advisor = codeSession.advisor_model || null;
  const advisorEffort = codeSession.advisor_effort ?? "max";
  const suggestedAdvisorId =
    catalog?.suggested_advisor_model || codeSession.suggested_advisor_model || key?.model || null;
  const suggestedAdvisor = resolveSuggestedAdvisor(suggestedAdvisorId, models, subsByName);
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
          <SubscriptionStatusNotices subscriptions={subscriptions} />
          <ModelRadioSection
            models={models}
            subsByName={subsByName}
            override={override}
            defaultLabel={defaultLabel}
            defaultSource={defaultSource}
            hasCustomOverride={hasCustomOverride}
            onUpdate={onUpdate}
            close={close}
          />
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
              subsByName={subsByName}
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
