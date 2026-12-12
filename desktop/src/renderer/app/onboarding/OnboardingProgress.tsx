// Bottom-left segmented onboarding page indicator (hidden on single-page onboarding flows).
import type { PageProgress } from "./steps";

export function OnboardingProgress({ progress }: { progress?: PageProgress | undefined }) {
  if (!progress || progress.total <= 1) return null;
  return (
    <output className="flex items-center gap-2 text-meta text-ink-3">
      <span aria-hidden="true" className="flex gap-1">
        {Array.from({ length: progress.total }, (_, at) => (
          <span
            key={at}
            className={`h-1 w-5 rounded-full ${at < progress.step ? "bg-done" : "bg-hair"}`}
          />
        ))}
      </span>
      Step {progress.step} of {progress.total}
    </output>
  );
}
