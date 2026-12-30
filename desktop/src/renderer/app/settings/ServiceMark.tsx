// The company behind a model, a key or a harness, by its mark on an engraved tile, in ink like
// every other icon. One with no mark known here keeps the bare icon of what it is.
import { Icon, type IconName } from "../../components/icon";
import { ProviderMark } from "../../components/provider-mark";
import { ConnectorMark, iconOf, logoOf } from "../connectors";

type Drawn = Parameters<typeof ProviderMark>[0]["provider"];

const DRAWN: readonly (readonly [RegExp, Drawn])[] = [
  [/claude|anthropic/i, "claude"],
  [/openai|chatgpt|codex/i, "chatgpt"],
  [/gemini|google/i, "gemini"],
];

export function ServiceMark({ name, icon = "chip" }: { name: string; icon?: IconName }) {
  const drawn = DRAWN.find(([words]) => words.test(name))?.[1];
  if (drawn)
    return (
      <span
        aria-hidden="true"
        data-service-mark={drawn}
        className="plate relative grid size-8 flex-none place-items-center rounded-inset [&_svg]:relative [&_svg]:size-4 [&_svg]:brightness-0 [[data-theme=dark]_&]:[&_svg]:invert"
      >
        <ProviderMark provider={drawn} />
      </span>
    );
  const id = name.toLowerCase().replaceAll(/[^a-z0-9]+/g, "");
  const known = [id, name.toLowerCase().replaceAll(/\W+/g, "-")].find(
    (one) => logoOf(one) || iconOf(one),
  );
  if (!known)
    return (
      <span
        aria-hidden="true"
        data-service-mark="icon"
        className="grid size-8 flex-none place-items-center text-ink-2"
      >
        <Icon name={icon} />
      </span>
    );
  return (
    <span aria-hidden="true" data-service-mark={known} className="flex-none">
      <ConnectorMark c={{ id: known, monogram: name }} size="s" />
    </span>
  );
}
