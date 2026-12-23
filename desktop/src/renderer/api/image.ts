// Settings › Image's read: every model Atlas can make pictures with, each provider's key (never the
// key itself), and the one in use (`image.get`); and signing in to the provider that makes Atlas a
// key of its own (`image.sign_in`), on its page in the user's browser.
import { queryOptions } from "@tanstack/react-query";
import type { ImageModelView, ImageView } from "../../contract/generated";
import { answerOf, type EngineClient } from "../../shared/engine-client";

export const IMAGE_KEY = ["image"] as const;

/** How often Atlas is asked whether the user's browser came back, and whether credit was bought. */
const WAITING_MS = 3_000;
const CREDIT_MS = 10_000;

/** How soon to ask again: while something the user does in their browser changes the answer. */
function again(view: ImageView | undefined): number | false {
  if (view?.models.some((model) => model.provider.sign_in?.waiting)) return WAITING_MS;
  return view?.credit?.watch ? CREDIT_MS : false;
}

export const imageQuery = (engine: EngineClient) =>
  queryOptions({
    queryKey: IMAGE_KEY,
    queryFn: () => engine.request("image.get", {}),
    refetchInterval: ({ state }) => (state.status === "error" ? false : again(state.data)),
  });

/** The model whose provider makes Atlas a key once the user signs in to it (OpenRouter's). */
export const signInModel = (view: ImageView | undefined): ImageModelView | null =>
  view?.models.find((model) => model.provider.sign_in) ?? null;

/** That model while Atlas has no key of its provider's, so signing in is worth offering. */
export function offeredSignIn(view: ImageView | undefined): ImageModelView | null {
  const model = signInModel(view);
  return model?.provider.key_from === null ? model : null;
}

/** Opens the provider's page in the user's browser; answers the name that page gives Atlas. */
export async function openImageSignIn(engine: EngineClient): Promise<string> {
  const relay = await window.atlas.signInRelay();
  const { url, shown_as } = await engine
    .once("image.sign_in", {
      provider: "openrouter",
      ...(relay !== null ? { relay_port: relay } : {}),
    })
    .then(answerOf);
  await window.atlas.openSignIn(url);
  return shown_as;
}
