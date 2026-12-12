export type ScrollPosition = {
  contentHeight: number;
  viewportHeight: number;
  offset: number;
};

export type ScrollChange =
  ScrollPosition | { contentHeight: number } | { viewportHeight: number };

// A null position follows the latest message.
export function readingPosition(
  previous: ScrollPosition | null,
  change: ScrollChange,
): ScrollPosition | null {
  const position =
    "offset" in change ? change : previous && { ...previous, ...change };
  if (!position) return null;
  const { contentHeight, viewportHeight, offset } = position;
  return contentHeight - viewportHeight - offset > 120 ? position : null;
}
