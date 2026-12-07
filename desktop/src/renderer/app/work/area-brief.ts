// What the user asked an area page's `Tune` to bring them there: the area's standing check, as
// Settings › What Atlas brings you reads it (`bringing.read`), saved with its area (one per area,
// so saving again replaces it) and taken out when saved empty. Atlas watches it as it watches any
// standing check. Null until the read answers, so `Tune` opens only on what was saved.
import { useBringing, useBringingChange } from "../../api/bringing";
import { toast } from "../../components/toast";
import { attempt } from "../../lib/attempt";
import { notSaved } from "../settings";
import type { AreaId } from "./areas";
import type { AreaBrief } from "./Noticed";

export function useAreaBrief(area: AreaId): AreaBrief | null {
  const page = useBringing().data;
  const change = useBringingChange();
  if (!page) return null;
  const text = page.standing_checks.find((each) => each.area === area)?.check ?? "";
  return {
    text,
    save: (next) => {
      if (next === text) return;
      const made = next
        ? change("bringing.add_check", { check: next, area })
        : change("bringing.remove_check", { check: text, area });
      void attempt(made).then((done) => {
        if (!done.ok) toast(notSaved(done.error, { refusals: true }));
      });
    },
  };
}
