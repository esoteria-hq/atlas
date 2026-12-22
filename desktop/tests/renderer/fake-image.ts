// The fake engine's Settings › Image (image.*): OpenAI, xAI and Black Forest Labs, none with a key
// and nobody making pictures, kept as the engine keeps them. A key is taken when it is `GOOD_KEY`;
// the first taken with nobody set up makes the pictures.
import type {
  ImageKeyResult,
  ImageModelView,
  ImageProviderId,
  ImageView,
} from "../../src/contract/generated";
import type { FakeEngine } from "./fake-engine";

const INVALID_PARAMS = -32602;
export const GOOD_KEY = "a-key-that-works";

const model = (
  id: string,
  name: string,
  provider: ImageProviderId,
  title: string,
  cannot = "",
): ImageModelView => ({
  id,
  name,
  provider: {
    id: provider,
    name: title,
    keys_at: `https://${provider}.example/keys`,
    key_from: null,
  },
  cannot,
});

export class FakeImage {
  chosen: string | null = null;
  /** Whether Atlas draws pictures itself, as on every model but one on the user's own server. */
  draws = false;
  /** Whether the user's ChatGPT plan makes the photographs, with none chosen. */
  onPlan = false;
  readonly models: ImageModelView[] = [
    model("openai-gpt-image-2", "GPT Image 2", "openai", "OpenAI"),
    model("xai-grok-imagine-image-2.0", "Grok Imagine 2.0", "xai", "xAI"),
    model(
      "bfl-flux-3.1-image",
      "FLUX 3.1",
      "bfl",
      "Black Forest Labs",
      "Needs prepaid credits on your Black Forest Labs account.",
    ),
  ];
  /** The keys each test asked about, typed or saved, in order. */
  readonly tested: (string | null)[] = [];

  readonly handlers: Pick<
    FakeEngine["handlers"],
    "image.get" | "image.choose" | "image.save_key" | "image.test_key" | "image.remove_key"
  > = {
    "image.get": (_params, { answer }) => answer(this.view()),
    "image.choose": ({ model: id }, { answer, refuse }) => {
      const chosen = this.models.find((each) => each.id === id);
      if (!chosen) return refuse({ code: INVALID_PARAMS, message: "No such model." });
      if (chosen.provider.key_from === null)
        return refuse({ code: INVALID_PARAMS, message: `Add your ${chosen.provider.name} key.` });
      this.chosen = id;
      answer(this.view());
    },
    "image.save_key": ({ provider, key, model }, { answer }) => {
      const target = this.of(provider);
      const typed = key ?? null;
      const works = typed === null ? target?.provider.key_from != null : typed === GOOD_KEY;
      if (works) {
        if (typed !== null) this.keyed(provider, "key_file");
        if (model && target) {
          const clean = model.trim();
          target.model = clean;
          target.name = clean;
          target.id = `${provider}:${clean}`;
          this.chosen = target.id;
        } else {
          this.chosen ??= target?.id ?? null;
        }
      }
      answer(this.checked(provider, works));
    },
    "image.test_key": ({ provider, key }, { answer }) => {
      this.tested.push(key ?? null);
      const typed = key ?? null;
      const works =
        typed === null ? this.of(provider)?.provider.key_from != null : typed === GOOD_KEY;
      const { said } = this.checked(provider, works);
      answer({ works, said });
    },
    "image.remove_key": ({ provider }, { answer }) => {
      this.keyed(provider, null);
      if (this.of(provider)?.id === this.chosen) this.chosen = null;
      answer(this.view());
    },
  };

  private of(id: ImageProviderId) {
    return this.models.find((each) => each.provider.id === id);
  }

  /** The provider's key is there, pasted in Settings or given to the engine, or not. */
  keyed(id: ImageProviderId, from: "key_file" | "environment" | null): void {
    for (const each of this.models) if (each.provider.id === id) each.provider.key_from = from;
  }

  private checked(id: ImageProviderId, works: boolean): ImageKeyResult {
    const name = this.of(id)?.provider.name ?? id;
    const said = works
      ? `Your ${name} key works.`
      : `${name} refused this key. Check you copied all of it.`;
    return { works, said, image: this.view() };
  }

  private view(): ImageView {
    return structuredClone({
      chosen: this.chosen,
      draws: this.draws,
      on_plan: this.onPlan,
      models: this.models,
    });
  }
}
