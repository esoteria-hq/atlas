// Where the window belongs when nothing else holds it: onboarding, Let Atlas back in, or Home.
// A bridge that can't answer counts as onboarding finished and nothing lost.
import type { Section } from "../shell/nav";

export async function landingPlace({ askLost }: { askLost: boolean }): Promise<Section> {
  const onboarded = await window.atlas.onboarding.isFinished().catch(() => true);
  if (!onboarded) return "onboarding";
  if (!askLost) return "home";
  const lost = await window.atlas.grants.lost().catch(() => []);
  return lost.length ? "grants" : "home";
}
