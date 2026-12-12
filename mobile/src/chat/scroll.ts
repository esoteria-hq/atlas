export type ScrollPosition = {
  contentHeight: number;
  viewportHeight: number;
  offset: number;
};

export type ScrollChange =
  | ScrollPosition
  | { contentHeight: number }
  | { viewportHeight: number };

// A null position follows the latest message.
export function readingPosition(
  previous: ScrollPosition | null,
  change: ScrollChange,
): ScrollPosition | null {
  if (!("offset" in change)) return previous;
  return change.contentHeight - change.viewportHeight - change.offset > 120
    ? change
    : null;
}
