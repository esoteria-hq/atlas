// One thing to ask Make for, standing on the shelf as what it would be: a page, a slide, a sheet, a
// picture. It is a blank of the thing, never a sample: the words on it are the ask's own.
import { KIND_MARK } from "./kinds";
import type { MakePrompt } from "./make-words";
import { PIECE_KIND_WORD } from "./make-words";
import { ShelfPiece, type Source } from "./shelf";

export const blankOf = (prompt: MakePrompt): Source => ({
  as: "blank",
  kind: prompt.kind,
  leaf: prompt.columns
    ? { as: "cells", head: prompt.columns, rows: [] }
    : prompt.blank.length > 0
      ? {
          as: "words",
          lines: prompt.blank.map((words, i) => ({ words, as: i === 0 ? "title" : "text" })),
        }
      : { as: "bare" },
});

export function StartCard({
  prompt,
  waits = false,
  onStart,
  onHint,
}: {
  prompt: MakePrompt;
  /** Nothing can be started while Atlas is out of reach. */
  waits?: boolean;
  onStart: () => void;
  /** The hand or the focus came to it, or left it: the box says what it would ask. */
  onHint: (words: string | null) => void;
}) {
  return (
    <ShelfPiece
      source={blankOf(prompt)}
      icon={KIND_MARK[prompt.kind]}
      title={prompt.short}
      word={PIECE_KIND_WORD[prompt.kind]}
      label={prompt.label}
      waits={waits}
      onOpen={onStart}
      onHeld={(held) => onHint(held ? prompt.words : null)}
    />
  );
}
