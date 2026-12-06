// Settings → Auto-review's numbers: how Auto Review did over the last 30 days.
import type { AutoReviewNumbersView } from "../../../contract/generated";
import { useAutoReviewNumbers } from "../../api/auto-review-numbers";

export function AutoReviewNumbers() {
  const read = useAutoReviewNumbers();
  if (!read.data) return null;
  return numbersWords(read.data).map((sentence, i) => (
    <span key={sentence}>
      {i > 0 && " "}
      {sentence}
    </span>
  ));
}

export function numbersWords(numbers: AutoReviewNumbersView): string[] {
  const { days, checked, stopped, then_allowed, then_denied, waiting } = numbers;
  if (checked === 0) return [`Last ${days} days: nothing checked yet.`];
  const actions = checked === 1 ? "action" : "actions";
  const first = `Last ${days} days: ${checked} ${actions} checked, ${stopped || "none"} stopped.`;
  if (stopped === 0) return [first];
  const after = [
    `You allowed ${then_allowed || "none"} of those anyway`,
    ...(then_denied ? [`turned down ${then_denied}`] : []),
    ...(waiting ? [`${waiting} ${waiting === 1 ? "waits" : "wait"} for you`] : []),
  ];
  const last = after.pop();
  const said = after.length ? `${after.join(", ")} and ${last}` : last;
  return [first, `${said}.`];
}
