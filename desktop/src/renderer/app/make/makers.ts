// Who makes a picture, where the user has a choice: Atlas's own drawing, whose parts they can click
// to change, or an image model, which is better at photographs and people.
import type { ImageView } from "../../../contract/generated";

export const MAKERS = ["auto", "drawing", "image_model"] as const;
/** `auto`: as Atlas's settings have it, with nothing said of it in the ask. */
export type Maker = (typeof MAKERS)[number];

export interface MakerChoice {
  readonly id: Maker;
  readonly word: string;
  readonly note: string;
}

/** Said while the choice is left to Atlas, which its key then doesn't repeat. */
export const ATLAS_PICKS = "Atlas picks";

const DRAWN: MakerChoice = {
  id: "drawing",
  word: "Drawn by Atlas",
  note: "Click any part to change it",
};

/** The choices, the one used unless another is picked first; none where only one can make it. */
export function makersOf(image: ImageView | undefined): readonly MakerChoice[] {
  if (!image?.draws) return [];
  const model = image.models.find((one) => one.id === image.chosen);
  if (model) return [{ id: "auto", word: model.name, note: "Best for photos and people" }, DRAWN];
  if (!image.on_plan) return [];
  return [
    { id: "auto", word: ATLAS_PICKS, note: "ChatGPT for photos and people, drawn for the rest" },
    DRAWN,
    { id: "image_model", word: "ChatGPT's image model", note: "Uses more of your plan's limit" },
  ];
}

/** How the ask says it, for the chat's model to pass on. */
export const saysMaker = (maker: Maker): string =>
  ({ auto: "", drawing: " Draw it in code.", image_model: " Use the image model." })[maker];
