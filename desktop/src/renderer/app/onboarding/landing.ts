// Where the window belongs when nothing else holds it (old Atlas main's `openAppWindow`):
// onboarding until this computer finished it, else Let Atlas back in while macOS has a permission
// lost, else Home. A bridge that can't answer counts as finished and nothing lost.
import type { Section } from "../shell/nav";

export async function landingPlace({ askLost }: { askLost: boolean }): Promise<Section> {
  const onboarded = await window.atlas.onboarding.isFinished().catch(() => true);
  if (!onboarded) return "onboarding";
  if (!askLost) return "home";
  const lost = await window.atlas.grants.lost().catch(() => []);
  return lost.length ? "grants" : "home";
}
