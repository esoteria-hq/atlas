// Who makes a picture, where the user has a choice: an image model, which is far ahead on detail,
// texture and realism, or Atlas's own drawing, whose parts they can click to change.
import type { ImageView } from "../../../contract/generated";

/** `auto`: the image model Atlas's settings have, with nothing said of it in the ask. */
export type Maker = "auto" | "drawing";

export interface MakerChoice {
  readonly id: Maker;
  readonly word: string;
  readonly note: string;
}

const RICHEST = "Richest detail and realism";

const DRAWN: MakerChoice = {
  id: "drawing",
  word: "Drawn by Atlas",
  note: "Change one part and the rest stays",
};

/** The choices, the one used unless another is picked first; none where only one can make it. */
export function makersOf(image: ImageView | undefined): readonly MakerChoice[] {
  if (!image?.draws) return [];
  const model = image.models.find((one) => one.id === image.chosen);
  if (model) return [{ id: "auto", word: model.name, note: RICHEST }, DRAWN];
  return image.on_plan ? [{ id: "auto", word: "ChatGPT's image model", note: RICHEST }, DRAWN] : [];
}

/** How the ask says it, for the chat's model to pass on. */
export const saysMaker = (maker: Maker): string => (maker === "drawing" ? " Draw it in code." : "");
