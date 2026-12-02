// The fake engine's Auto Review numbers (auto_review.numbers): nothing checked until a test sets
// what the last 30 days held.
import type { AutoReviewNumbersView } from "../../src/contract/generated";
import type { FakeEngine } from "./fake-engine";

export class FakeAutoReviewNumbers {
  numbers: AutoReviewNumbersView = {
    days: 30,
    checked: 0,
    allowed: 0,
    stopped: 0,
    then_allowed: 0,
    then_denied: 0,
    waiting: 0,
  };

  readonly handlers: Pick<FakeEngine["handlers"], "auto_review.numbers"> = {
    "auto_review.numbers": (_params, { answer }) => answer(structuredClone(this.numbers)),
  };
}
