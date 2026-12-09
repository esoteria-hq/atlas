// Shared section frame for every Settings tab.
import { type ReactNode, useId } from "react";
import { type SettingsTab, TABS } from "./settings-parts";

export function SettingsFrame({ tab, children }: { tab: SettingsTab; children: ReactNode }) {
  const label = TABS.find(([key]) => key === tab)?.[1] ?? "";
  const heading = useId();
  return (
    <section
      id={`settings-${tab}`}
      aria-labelledby={heading}
      className="flex min-w-0 max-w-[640px] flex-col gap-7"
    >
      <h2 id={heading} className="m-0 mt-1 text-[20px] leading-[1.3] font-bold text-ink">
        {label}
      </h2>
      {children}
    </section>
  );
}
