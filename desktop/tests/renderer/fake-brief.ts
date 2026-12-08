// The fake engine's brief settings and regeneration: brief.settings, brief.configure and
// brief.generate.
import type { FakeEngine } from "./fake-engine";

type BriefMethod = "brief.settings" | "brief.configure" | "brief.generate";

export function briefHandlers(engine: FakeEngine): Pick<FakeEngine["handlers"], BriefMethod> {
  const settings = () => ({
    morning: engine.morningBrief,
    pre: true,
    post: true,
    morning_time: engine.morningTime,
    timezone: "Asia/Kolkata",
    pre_lead: "day_before" as const,
    pre_meetings: "all" as const,
    post_meetings: "all" as const,
  });
  return {
    "brief.settings": (_, { answer }) => answer(settings()),
    "brief.configure": ({ morning, morning_time }, { answer }) => {
      if (morning_time != null) engine.morningTime = morning_time;
      if (morning != null) engine.morningBrief = morning;
      answer(settings());
    },
    "brief.generate": (params, reply) => engine.calendar.tryBriefAgain(params, reply),
  };
}
