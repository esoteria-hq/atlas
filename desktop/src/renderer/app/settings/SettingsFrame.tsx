// Shared section frame for every Settings tab.
import { type ReactNode, useId } from "react";
import { type SettingsTab, TABS } from "./settings-parts";

export function SettingsFrame({
  tab,
  action,
  children,
}: {
  tab: SettingsTab;
  action?: ReactNode;
  children: ReactNode;
}) {
  const normalized =
    tab === "speech" ||
    tab === "audio" ||
    tab === "image" ||
    tab === "video" ||
    tab === "decision" ||
    tab === "embeddings"
      ? "model"
      : tab;
  const label = TABS.find(([key]) => key === normalized)?.[1] ?? "";
  const heading = useId();
  return (
    <section
      id={`settings-${normalized}`}
      aria-labelledby={heading}
      className="flex min-w-0 max-w-[640px] flex-col gap-6"
    >
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2 id={heading} className="m-0 mt-1 text-[20px] leading-[1.3] font-medium text-ink">
          {label}
        </h2>
        {action && <div className="flex items-center gap-2">{action}</div>}
      </div>
      {children}
    </section>
  );
}
